"""Phase 8: recordings + replay mode, bring-your-own-key runs, abuse limits, key redaction
(PLAN.md §7.5, §16)."""

import io
import logging
from datetime import timedelta

import pytest

from app.agent.schemas import BBox, ClarifyQuestion
from app.core import redact
from app.demo.recordings import RecordingError, RecordingStore
from app.demo.replay import delays, prune_replays
from app.llm.base import LLMAuthError
from app.rag.service import Knowledge
from app.runs.launcher import active_runs, build_context, recover_runs
from app.runs.models import RunEvent, RunRecord, now
from tests.fakes import FakeExamples, FakeProvider, FakeRenderer, sample_analysis
from tests.test_hitl import client, types
from tests.test_runs_api import build_app, settings, start_run, wait_for_tasks  # noqa: F401

KEY = "sk-ant-api03-visitorkey-ABCDEFGHIJKLMNOP"


async def finished_run(settings):  # noqa: F811
    app = build_app(settings, FakeProvider(critiques=[0.95]), FakeRenderer(scores=[(0.95, 0.97)]))
    res = await start_run(app)
    run_id = res.json()["run_id"]
    await wait_for_tasks(app)
    return app, run_id


def record(app, run_id, slug="pricing-demo"):
    recordings = RecordingStore(app.state.recordings.root)
    return recordings.record(app.state.store, run_id, slug=slug, title="Pricing page")


# --- recordings and replay ------------------------------------------------------------------


async def test_recording_keeps_what_replay_needs_and_nothing_private(settings):  # noqa: F811
    app, run_id = await finished_run(settings)
    rec = record(app, run_id)
    folder = app.state.recordings.dir(rec.slug)
    assert (folder / "events.jsonl").exists() and (folder / "iterations/0/render.png").exists()
    assert not (folder / "llm_calls.jsonl").exists() and not (folder / "llm.png").exists()
    assert rec.score is not None and rec.first_score is not None and rec.iterations >= 1
    with pytest.raises(RecordingError, match="exists"):
        record(app, run_id)
    with pytest.raises(RecordingError):
        app.state.recordings.dir("../etc")


async def test_replay_streams_the_recorded_events_and_serves_recorded_assets(settings):  # noqa: F811
    settings.replay_max_gap_s = 0
    app, run_id = await finished_run(settings)
    record(app, run_id)
    async with client(app) as c:
        info = (await c.get("/api/demo")).json()
        assert info["recordings"] == 1 and info["live"] is True
        listed = (await c.get("/api/recordings")).json()
        assert listed[0]["slug"] == "pricing-demo"
        res = await c.post("/api/recordings/pricing-demo/replay", json={"speed": 4})
        assert res.status_code == 201, res.text
        replay_id = res.json()["run_id"]
        await wait_for_tasks(app)

        original = [e.type for e in app.state.bus.history(run_id)]
        assert types(app, replay_id) == original
        started = app.state.bus.history(replay_id)[0].data
        assert started["replay"]["slug"] == "pricing-demo" and started["replay"]["speed"] == 4

        snap = (await c.get(f"/api/runs/{replay_id}")).json()
        assert snap["run"]["replay_of"] == "pricing-demo"
        assert snap["run"]["status"] == "succeeded" and snap["files"]
        asset = await c.get(f"/api/runs/{replay_id}/assets/iterations/0/render.png")
        assert asset.status_code == 200
        # The replay run folder holds only its record and events.
        names = {p.name for p in app.state.store.run_dir(replay_id).iterdir()}
        assert names == {"run.json", "events.jsonl"}
        # No LLM calls, so replays don't show up in spend.
        assert (await c.get("/api/costs")).json()["total"]["runs"] == 1


async def test_unknown_recording_and_replay_rate_limit(settings):  # noqa: F811
    settings.replay_max_gap_s = 0
    settings.replays_per_hour_per_ip = 1
    app, run_id = await finished_run(settings)
    record(app, run_id)
    async with client(app) as c:
        assert (await c.post("/api/recordings/nope/replay")).status_code == 404
        assert (await c.post("/api/recordings/pricing-demo/replay")).status_code == 201
        res = await c.post("/api/recordings/pricing-demo/replay")
        assert res.status_code == 429 and "Try again" in res.json()["detail"]
    await wait_for_tasks(app)


def test_replay_delays_follow_the_recording_but_skip_long_waits():
    t0 = now()
    events = [
        RunEvent(seq=i + 1, type="step_started", ts=t0 + timedelta(seconds=s))
        for i, s in enumerate([0, 1, 1.5, 61])
    ]
    assert delays(events, speed=2, max_gap=3) == [0.0, 0.5, 0.25, 3.0]


async def test_interactive_pauses_are_cut_from_recordings(settings):  # noqa: F811
    analysis = sample_analysis()
    analysis.questions = [
        ClarifyQuestion(
            question="Toggle or tabs?",
            options=["Toggle", "Tabs"],
            default="Toggle",
            impact="high",
            region=BBox(x=0.1, y=0.1, width=0.2, height=0.1),
        )
    ]
    app = build_app(
        settings,
        FakeProvider(critiques=[0.95], analysis=analysis),
        FakeRenderer(scores=[(0.95, 0.97)]),
    )
    res = await start_run(app, interactive="true")
    run_id = res.json()["run_id"]
    await wait_for_tasks(app)
    async with client(app) as c:
        await c.post(f"/api/runs/{run_id}/answer", json={"answers": []})
        await wait_for_tasks(app)
        await c.post(f"/api/runs/{run_id}/approve", json={"save": False})
        await wait_for_tasks(app)
    rec = record(app, run_id)
    kinds = [e.type for e in app.state.recordings.events(rec.slug)]
    assert "awaiting_user" not in kinds and "resumed" not in kinds and "reviewed" not in kinds
    assert app.state.recordings.events(rec.slug)[0].data["interactive"] is False
    assert [e.seq for e in app.state.recordings.events(rec.slug)] == list(range(1, len(kinds) + 1))


def test_old_replays_are_pruned(tmp_path):
    from app.runs.store import RunStore

    store = RunStore(tmp_path)
    old = RunRecord(
        run_id="a" * 32,
        status="succeeded",
        provider="gemini",
        model="m",
        viewport={"width": 100, "height": 100},
        original_size=(100, 100),
        replay_of="x1",
        created_at=now() - timedelta(hours=30),
    )
    keep = old.model_copy(update={"run_id": "b" * 32, "replay_of": None})
    store.create(old)
    store.create(keep)
    assert prune_replays(store, retention_hours=24) == 1
    assert not store.exists("a" * 32) and store.exists("b" * 32)


# --- replay mode and BYOK -------------------------------------------------------------------


def byok_app(settings, provider):  # noqa: F811
    settings.byok_enabled = True
    provider.name, provider.model = "anthropic", "claude-opus-5-5"
    app = build_app(settings, provider, FakeRenderer(scores=[(0.95, 0.97)]))
    calls: list[dict] = []

    def factory(_settings, **kwargs):
        calls.append(kwargs)
        return provider

    from app.api.deps import get_provider_factory

    app.dependency_overrides[get_provider_factory] = lambda: factory
    return app, calls


async def test_replay_mode_refuses_server_key_runs(settings):  # noqa: F811
    settings.app_mode = "replay"
    app = build_app(settings, FakeProvider(), FakeRenderer())
    res = await start_run(app)
    assert res.status_code == 409 and "own API key" in res.json()["detail"]
    async with client(app) as c:
        info = (await c.get("/api/demo")).json()
    assert info["live"] is False and info["byok"] is False and info["model"] is None


async def test_visitor_key_runs_live_and_is_never_stored(settings):  # noqa: F811
    settings.app_mode = "replay"
    settings.anthropic_api_key = None  # the public demo has no server key
    provider = FakeProvider(critiques=[0.95])
    app, calls = byok_app(settings, provider)
    app.state.knowledge = Knowledge(examples=FakeExamples())
    async with client(app) as c:
        info = (await c.get("/api/demo")).json()
        assert info["byok"] and info["byok_models"]["anthropic"][0] == "claude-opus-5-5"
        res = await c.post(
            "/api/runs",
            files={"image": ("s.png", _png(), "image/png")},
            data={"provider": "anthropic", "model": "claude-sonnet-5-5"},
            headers={"X-Provider-Key": KEY},
        )
    assert res.status_code == 201, res.text
    run_id = res.json()["run_id"]
    await wait_for_tasks(app)
    assert calls == [{"api_key": KEY, "provider": "anthropic", "model": "claude-sonnet-5-5"}]
    assert provider.key_checks == 1
    record_ = app.state.store.load_record(run_id)
    assert record_.byok and record_.status == "succeeded"
    # The key appears in no file the run wrote.
    for path in app.state.store.run_dir(run_id).rglob("*"):
        if path.is_file():
            assert KEY.encode() not in path.read_bytes(), path
    # Visitor runs don't use the owner's examples (nor become one).
    ctx = build_context(app, settings, provider, record_, design_system=None)
    assert ctx.examples is None
    async with client(app) as c:
        assert (await c.post(f"/api/runs/{run_id}/example")).status_code == 403
    # And they don't count toward the owner's daily cap.
    from app.runs.costs import spent_today

    assert spent_today(app.state.store) == 0


async def test_byok_rejections(settings):  # noqa: F811
    provider = FakeProvider()
    app = build_app(settings, provider, FakeRenderer())
    res = await _byok_post(app, {"provider": "anthropic"})
    assert res.status_code == 400 and "doesn't accept" in res.json()["detail"]

    app, _ = byok_app(settings, provider)
    assert (await _byok_post(app, {"provider": "openai"})).status_code == 400
    assert (await _byok_post(app, {"provider": "gemini", "model": "gpt-9"})).status_code == 400
    assert (await _byok_post(app, {}, key="not a key")).status_code == 400

    provider.key_error = LLMAuthError("The Anthropic API key was rejected.")
    res = await _byok_post(app, {})
    assert res.status_code == 401 and "rejected" in res.json()["detail"]
    assert app.state.store.list_records() == []  # nothing created for a bad key


async def test_run_rate_limit_and_concurrency_cap(settings):  # noqa: F811
    settings.runs_per_hour_per_ip = 1
    app = build_app(settings, FakeProvider(critiques=[0.95]), FakeRenderer(scores=[(0.95, 0.97)]))
    assert (await start_run(app)).status_code == 201
    await wait_for_tasks(app)
    res = await start_run(app)
    assert res.status_code == 429 and "Too many runs" in res.json()["detail"]

    settings.runs_per_hour_per_ip = 10
    settings.max_concurrent_runs = 1
    active_runs(app).add("x" * 32)
    assert (await start_run(app)).status_code == 503


async def test_paused_byok_run_needs_the_key_again(settings):  # noqa: F811
    provider = FakeProvider(critiques=[0.95])
    app, _ = byok_app(settings, provider)
    res = await _byok_post(app, {"interactive": "true"})
    run_id = res.json()["run_id"]
    await wait_for_tasks(app)
    assert app.state.store.load_record(run_id).status == "awaiting_user"  # review
    async with client(app) as c:
        res = await c.post(f"/api/runs/{run_id}/approve", json={"save": True})
        assert res.status_code == 401 and "key again" in res.json()["detail"]
        res = await c.post(
            f"/api/runs/{run_id}/approve", json={"save": True}, headers={"X-Provider-Key": KEY}
        )
        assert res.status_code == 200, res.text
    await wait_for_tasks(app)
    record_ = app.state.store.load_record(run_id)
    assert record_.status == "succeeded"
    reviewed = [e.data for e in app.state.bus.history(run_id) if e.type == "reviewed"]
    assert reviewed[-1]["saved"] is False  # approving never saves a visitor's run


async def test_restart_closes_running_byok_and_replay_runs(settings):  # noqa: F811
    app = build_app(settings, FakeProvider(), FakeRenderer())
    app.state.checkpointer_kind = "postgres"
    base = dict(
        provider="anthropic",
        model="m",
        viewport={"width": 100, "height": 100},
        original_size=(100, 100),
    )
    app.state.store.create(RunRecord(run_id="a" * 32, byok=True, **base))
    app.state.store.create(RunRecord(run_id="b" * 32, replay_of="x1", **base))
    app.state.store.create(RunRecord(run_id="c" * 32, byok=True, status="awaiting_user", **base))
    counts = await recover_runs(app, settings, lambda _s: FakeProvider())
    assert counts["closed"] == 2 and counts["waiting"] == 1
    assert "key isn't stored" in app.state.store.load_record("a" * 32).error


# --- redaction --------------------------------------------------------------------------------


def test_logs_never_contain_api_keys():
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.addFilter(redact.RedactFilter())
    log = logging.getLogger("test.redact")
    log.addHandler(handler)
    log.propagate = False
    try:
        log.warning("key %s and google AIza%s", KEY, "x" * 35)
        log.warning('headers {"x-provider-key": "abc123"}')
        try:
            raise ValueError(f"bad key {KEY}")
        except ValueError:
            log.exception("failed")
    finally:
        log.removeHandler(handler)
    out = stream.getvalue()
    assert KEY not in out and "AIza" not in out and "abc123" not in out
    assert out.count("[redacted]") == 4


# --- helpers ---------------------------------------------------------------------------------


def _png() -> bytes:
    from tests.fakes import png_bytes

    return png_bytes(800, 600)


async def _byok_post(app, form: dict, key: str = KEY):
    async with client(app) as c:
        return await c.post(
            "/api/runs",
            files={"image": ("s.png", _png(), "image/png")},
            data=form,
            headers={"X-Provider-Key": key},
        )
