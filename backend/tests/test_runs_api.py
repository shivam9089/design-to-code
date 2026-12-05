import asyncio
import json

import httpx
import pytest
from pydantic import SecretStr

from app.api.deps import get_provider_factory
from app.core.config import Settings, get_settings
from app.demo.recordings import RecordingStore
from app.llm.base import LLMRefusalError
from app.main import create_app
from app.runs.events import EventBus
from app.runs.store import RunStore
from tests.fakes import FakeProvider, FakeRenderer, make_call, png_bytes


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        _env_file=None,
        llm_provider="anthropic",
        anthropic_api_key=SecretStr("sk-test"),
        data_dir=tmp_path,
        max_iterations=4,
        target_score=0.9,
    )


def build_app(settings: Settings, provider: FakeProvider, renderer: FakeRenderer):
    app = create_app()
    app.state.store = RunStore(settings.data_dir)
    app.state.bus = EventBus(app.state.store)
    app.state.renderer = renderer
    app.state.tasks = set()
    app.state.recordings = RecordingStore(settings.recordings_dir)
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_provider_factory] = lambda: lambda _s: provider
    return app


async def start_run(app, image: bytes | None = None, **form) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.post(
            "/api/runs",
            files={"image": ("shot.png", image or png_bytes(800, 600), "image/png")},
            data=form,
        )


async def wait_for_tasks(app) -> None:
    await asyncio.gather(*list(app.state.tasks))


def event_types(app, run_id: str) -> list[str]:
    return [e.type for e in app.state.bus.history(run_id)]


async def test_run_happy_path_streams_steps_and_saves_outputs(settings):
    provider, renderer = FakeProvider(), FakeRenderer()
    app = build_app(settings, provider, renderer)

    resp = await start_run(app)
    assert resp.status_code == 201
    run_id = resp.json()["run_id"]
    assert resp.json()["viewport"] == {"width": 800, "height": 600}
    await wait_for_tasks(app)

    types = event_types(app, run_id)
    assert types[0] == "run_started"
    assert types[-1] == "run_finished"
    for expected in [
        "analysis",
        "code_delta",
        "file_updated",
        "render_done",
        "llm_call",
        "scored",
        "iteration_finished",
        "finalized",
    ]:
        assert expected in types
    assert provider.calls[:3] == ["analyze", "generate", "critique"]

    files, viewport = renderer.requests[0]
    assert files["App.tsx"].startswith("export default function App()")
    assert viewport.width == 800

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        snap = (await client.get(f"/api/runs/{run_id}")).json()
        assert snap["run"]["status"] == "succeeded"
        assert snap["run"]["total_cost_usd"] == pytest.approx(0.01 * len(provider.calls))
        assert snap["files"]["App.tsx"].startswith("export default")
        assert set(snap["assets"]) >= {"original.png", "reference.png", "render.png", "render.html"}

        html = await client.get(f"/api/runs/{run_id}/assets/render.html")
        assert html.headers["content-type"].startswith("text/plain")  # never served as HTML
        assert (await client.get(f"/api/runs/{run_id}/assets/llm_calls.jsonl")).status_code == 404

        # SSE replays the full history for a finished run, then closes.
        sse = await client.get(f"/api/runs/{run_id}/events")
        payloads = [
            json.loads(line[5:]) for line in sse.text.splitlines() if line.startswith("data:")
        ]
        assert [p["type"] for p in payloads] == types

        # Reconnect with Last-Event-ID: only the missed events come back.
        sse = await client.get(f"/api/runs/{run_id}/events", headers={"Last-Event-ID": "3"})
        seqs = [json.loads(line[5:])["seq"] for line in sse.text.splitlines() if "data:" in line]
        assert seqs[0] == 4


async def test_llm_failure_is_reported_and_billed(settings):
    refusal = LLMRefusalError("declined", call=make_call("analyze", cost=0.005))
    app = build_app(settings, FakeProvider(structured_error=refusal), FakeRenderer())

    run_id = (await start_run(app)).json()["run_id"]
    await wait_for_tasks(app)

    history = app.state.bus.history(run_id)
    error = next(e for e in history if e.type == "error")
    assert error.data == {"step": "analyze", "kind": "refusal", "message": "declined"}
    assert history[-1].data["status"] == "failed"
    record = app.state.store.load_record(run_id)
    assert record.total_cost_usd == pytest.approx(0.005)


async def test_render_errors_complete_with_errors(settings):
    app = build_app(settings, FakeProvider(), FakeRenderer(ok=False))
    run_id = (await start_run(app)).json()["run_id"]
    await wait_for_tasks(app)
    assert app.state.store.load_record(run_id).status == "completed_with_errors"


async def test_missing_api_key_is_rejected(tmp_path):
    settings = Settings(_env_file=None, data_dir=tmp_path)
    app = build_app(settings, FakeProvider(), FakeRenderer())
    resp = await start_run(app)
    assert resp.status_code == 400
    assert "ANTHROPIC_API_KEY" in resp.json()["detail"]


async def test_invalid_image_is_rejected(settings):
    app = build_app(settings, FakeProvider(), FakeRenderer())
    resp = await start_run(app, image=b"not an image")
    assert resp.status_code == 422


async def test_unknown_run_is_404(settings):
    app = build_app(settings, FakeProvider(), FakeRenderer())
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        assert (await client.get("/api/runs/" + "0" * 32)).status_code == 404
        assert (await client.get("/api/runs/../../etc")).status_code == 404


async def test_render_is_scored_against_the_reference(settings):
    renderer = FakeRenderer()
    app = build_app(settings, FakeProvider(), renderer)
    run_id = (await start_run(app)).json()["run_id"]
    await wait_for_tasks(app)

    # The diff compares the reference image (original at viewport size) with the render.
    reference, render = renderer.diff_requests[0]
    assert reference == app.state.store.load_bytes(run_id, "reference.png")
    assert render == app.state.store.load_bytes(run_id, "render.png")

    scored = [e for e in app.state.bus.history(run_id) if e.type == "scored"]
    data = scored[0].data
    # 0.4 × SSIM 0.75 + 0.2 × pixel 0.9 + 0.4 × critique 0.8 = 0.8
    assert data["score"] == pytest.approx(0.8, abs=1e-3)
    assert data["regions"][0]["severity"] == "high"

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        snap = (await client.get(f"/api/runs/{run_id}")).json()
        assert snap["run"]["score"] == pytest.approx(0.8, abs=1e-3)
        assert snap["score"]["ssim"] == 0.75
        assert "diff.png" in snap["assets"]
        heatmap = await client.get(f"/api/runs/{run_id}/assets/diff.png")
        assert heatmap.status_code == 200 and heatmap.headers["content-type"] == "image/png"


async def test_diff_failure_keeps_the_render(settings):
    app = build_app(settings, FakeProvider(), FakeRenderer(diff_error=True))
    run_id = (await start_run(app)).json()["run_id"]
    await wait_for_tasks(app)

    record = app.state.store.load_record(run_id)
    assert record.status == "failed"  # nothing could be scored
    assert record.score is None
    assert app.state.store.asset_path(run_id, "render.png") is not None
    errors = [e.data for e in app.state.bus.history(run_id) if e.type == "error"]
    assert errors[0]["step"] == "evaluate"
