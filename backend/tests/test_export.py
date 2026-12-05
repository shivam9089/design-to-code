"""Phase 10 export: a finished run's code as a zip (or JSON for StackBlitz)."""

import io
import zipfile
from pathlib import Path

from app.rag.service import Knowledge
from tests.fakes import FakeDesignSystems, FakeProvider, FakeRenderer
from tests.test_demo import finished_run, record
from tests.test_hitl import client
from tests.test_runs_api import build_app, settings, start_run  # noqa: F401


async def test_export_zip_and_json(settings):  # noqa: F811
    app, run_id = await finished_run(settings)
    async with client(app) as c:
        res = await c.get(f"/api/runs/{run_id}/export")
        assert res.status_code == 200
        assert res.headers["content-type"] == "application/zip"
        assert res.headers["content-disposition"].endswith('.zip"')
        names = zipfile.ZipFile(io.BytesIO(res.content)).namelist()
        assert any(n.endswith("/src/App.tsx") for n in names)
        assert any(n.endswith("/package.json") for n in names)

        data = (await c.get(f"/api/runs/{run_id}/export?format=json")).json()
        assert "src/App.tsx" in data["files"] and data["name"].startswith("generated-ui")
        assert (await c.get(f"/api/runs/{'f' * 32}/export")).status_code == 404


async def test_running_runs_cannot_be_exported(settings):  # noqa: F811
    app = build_app(settings, FakeProvider(), FakeRenderer())
    res = await start_run(app)
    async with client(app) as c:
        assert (await c.get(f"/api/runs/{res.json()['run_id']}/export")).status_code == 409


async def test_replay_exports_the_recording_with_its_title(settings):  # noqa: F811
    settings.replay_max_gap_s = 0
    app, run_id = await finished_run(settings)
    record(app, run_id)
    async with client(app) as c:
        replay_id = (await c.post("/api/recordings/pricing-demo/replay")).json()["run_id"]
        from tests.test_runs_api import wait_for_tasks

        await wait_for_tasks(app)
        data = (await c.get(f"/api/runs/{replay_id}/export?format=json")).json()
    assert data["title"] == "Pricing page" and data["name"] == "pricing-page"


ACME = Path(__file__).resolve().parents[2] / "data/design-systems/acme"


def acme_files() -> tuple[bytes, dict[str, str]]:
    components = {p.name: p.read_text() for p in (ACME / "components").glob("*.tsx")}
    return (ACME / "tokens.json").read_bytes(), components


async def test_design_system_files_and_tokens_are_included(settings):  # noqa: F811
    systems = FakeDesignSystems()
    ds = await systems.create(*acme_files())
    app, run_id = await finished_run(settings)
    rec = app.state.store.load_record(run_id)
    rec.design_system_id = ds.id
    app.state.store.save_record(rec)
    app.state.knowledge = Knowledge(design_systems=systems)
    async with client(app) as c:
        res = await c.get(f"/api/runs/{run_id}/export?format=json")
    assert res.status_code == 200
    sent = app.state.renderer.exported
    assert "@theme" in sent["theme_css"]
    assert any(path.startswith("ds/") for path in sent["files"])
