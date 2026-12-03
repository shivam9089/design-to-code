"""Design systems and saved examples: Postgres storage, search, retrieval, the API, and how the
agent loop uses them. Store tests use a throwaway schema and are skipped without Postgres."""

import asyncio
import io
import json
import uuid
from datetime import datetime

import httpx
import pytest
from PIL import Image

from app.agent.checkpoint import _postgres_reachable
from app.core.config import Settings
from app.designsys.service import DesignSystem, DesignSystemService
from app.rag.chunking import load_kb
from app.rag.examples import Example, ExampleStore
from app.rag.ingest import ingest
from app.rag.retrieval import RagService
from app.rag.search import HybridSearch
from app.rag.service import Knowledge
from app.rag.store import ChunkStore, open_pool
from tests.fakes import (
    FakeDesignSystems,
    FakeEmbedder,
    FakeExamples,
    FakeImageEmbedder,
    FakeProvider,
    FakeRag,
    FakeRenderer,
    sample_analysis,
)
from tests.test_designsys import ACME, acme_files, acme_tokens
from tests.test_rag import write_kb
from tests.test_runs_api import build_app, settings, start_run, wait_for_tasks  # noqa: F401

DB = Settings(_env_file=None).database_url
POSTGRES_UP = asyncio.run(_postgres_reachable(DB))
needs_db = pytest.mark.skipif(not POSTGRES_UP, reason="Postgres is not running")


def png(color: tuple[int, int, int], accent: tuple[int, int, int] | None = None) -> bytes:
    img = Image.new("RGB", (160, 100), color)
    if accent:
        img.paste(accent, (20, 20, 140, 60))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def acme() -> DesignSystem:
    tokens = acme_tokens()
    return DesignSystem(
        id="abc123def456",
        name=tokens.name,
        tokens=tokens,
        files=acme_files(),
        created_at=datetime.now().astimezone(),
    )


@pytest.fixture
async def pool():
    schema = f"test_lib_{uuid.uuid4().hex[:8]}"
    p = open_pool(DB)
    await p.open()
    try:
        yield p, schema
    finally:
        async with p.connection() as conn:
            await conn.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await p.close()


# --- design systems in Postgres ------------------------------------------------------------


@needs_db
async def test_design_system_is_stored_indexed_and_deleted(pool, tmp_path):
    p, schema = pool
    chunks = ChunkStore(p, schema=schema)
    service = DesignSystemService(p, chunks, FakeEmbedder(), schema=schema)
    await service.ensure_schema()
    # The component knowledge base is in the same table.
    await ingest(chunks, FakeEmbedder(), load_kb(write_kb(tmp_path)), progress=lambda _: None)

    ds = await service.create((ACME / "tokens.json").read_bytes(), acme_files())
    assert [s["name"] for s in await service.list()] == ["Acme"]
    loaded = await service.get(ds.id)
    assert loaded.tokens.color["brand-600"] == "#0d9488"
    assert loaded.files == acme_files()
    assert "--color-brand-600: #0d9488;" in loaded.theme_css
    assert loaded.mounted_files["ds/PlanCard.tsx"].startswith("/**")
    assert await chunks.count(ds.library) == 3 * 2 + 5  # usage+source per file, 5 token groups

    search = HybridSearch(chunks, FakeEmbedder(), None)
    hits = await search.search("pricing plan card", k=3, libraries=[ds.library], mode="hybrid")
    assert hits[0].component == "PlanCard"

    # Re-ingesting the knowledge base leaves design-system chunks alone.
    await ingest(chunks, FakeEmbedder(), load_kb(write_kb(tmp_path)), progress=lambda _: None)
    assert await chunks.count(ds.library) == 11

    assert await service.delete(ds.id) is True
    assert await service.get(ds.id) is None
    assert await chunks.count(ds.library) == 0
    assert await chunks.count("shadcn") > 0


@needs_db
async def test_retrieval_prefers_design_system_components(pool, tmp_path):
    p, schema = pool
    chunks = ChunkStore(p, schema=schema)
    service = DesignSystemService(p, chunks, FakeEmbedder(), schema=schema)
    await service.ensure_schema()
    await ingest(chunks, FakeEmbedder(), load_kb(write_kb(tmp_path)), progress=lambda _: None)
    ds = await service.create((ACME / "tokens.json").read_bytes(), acme_files())

    rag = RagService(
        chunks, HybridSearch(chunks, FakeEmbedder(), None), budget_chars=20_000, mode="hybrid"
    )
    analysis = sample_analysis()
    analysis.sections[0].components = ["pricing plan card", "billing toggle"]
    result = await rag.retrieve(analysis.model_copy(update={"icons": []}), ds)

    chosen = {(c["library"], c["name"]) for c in result["components"]}
    assert ("ds", "PlanCard") in chosen and ("shadcn", "switch") in chosen
    assert '## Design-system components ("Acme")' in result["context"]
    # Every design-system component's usage is listed, retrieved or not.
    assert '### StatCard\n```tsx\nimport { StatCard } from "./ds/StatCard"' in result["context"]
    assert "KPI tile for dashboards" in result["context"]
    assert "### PlanCard (design-system component" in result["context"]
    assert "Source of ./ds/PlanCard" in result["context"]

    # Without the design system, the same query cannot see its components.
    plain = await rag.retrieve(analysis.model_copy(update={"icons": []}))
    assert all(c["library"] == "shadcn" for c in plain["components"])
    assert "./ds/" not in plain["context"]


# --- examples ------------------------------------------------------------------------------


@needs_db
async def test_examples_are_found_by_visual_similarity(pool):
    p, schema = pool
    store = ExampleStore(
        p, FakeImageEmbedder(), FakeEmbedder(), schema=schema, min_score=0.85, min_similarity=0.8
    )
    await store.ensure_schema()
    teal, red = png((255, 255, 255), (13, 148, 136)), png((20, 20, 20), (220, 38, 38))
    for run_id, image, score in [
        ("a" * 32, teal, 0.9),
        ("b" * 32, red, 0.92),
        ("c" * 32, teal, 0.6),
    ]:
        await store.save(
            run_id=run_id,
            image_png=image,
            analysis=sample_analysis(),
            files={"App.tsx": f"// {run_id[0]}"},
            score=score,
            design_system_id=None,
            provider="fake",
            model="fake-model",
        )
    assert await store.count() == 3

    found = await store.similar(teal, sample_analysis(), k=2)
    # "c" looks the same but scored below min_score; "b" is too different.
    assert [e.run_id for e in found] == ["a" * 32]
    assert found[0].similarity > 0.95 and found[0].files == {"App.tsx": "// a"}
    assert await store.similar(teal, sample_analysis(), exclude_run_id="a" * 32) == []
    everything = await store.similar(teal, sample_analysis(), k=5, apply_thresholds=False)
    assert [e.run_id[0] for e in everything] == ["a", "c", "b"]

    assert [e["run_id"][0] for e in await store.list()] == ["c", "b", "a"]
    assert await store.delete("a" * 32) and not await store.has("a" * 32)


# --- API -----------------------------------------------------------------------------------


@needs_db
async def test_design_system_api(pool, settings):  # noqa: F811
    p, schema = pool
    chunks = ChunkStore(p, schema=schema)
    service = DesignSystemService(p, chunks, FakeEmbedder(), schema=schema)
    await service.ensure_schema()
    app = build_app(settings, FakeProvider(), FakeRenderer())
    app.state.knowledge = Knowledge(
        design_systems=service, search=HybridSearch(chunks, FakeEmbedder(), None)
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        files = [
            ("tokens", ("tokens.json", (ACME / "tokens.json").read_bytes(), "application/json"))
        ]
        files += [("components", (n, s.encode(), "text/plain")) for n, s in acme_files().items()]
        res = await client.post("/api/design-systems", files=files)
        assert res.status_code == 201, res.text
        created = res.json()
        assert created["name"] == "Acme" and created["components"] == [
            "Pill",
            "PlanCard",
            "StatCard",
        ]

        assert [d["id"] for d in (await client.get("/api/design-systems")).json()] == [
            created["id"]
        ]
        detail = (await client.get(f"/api/design-systems/{created['id']}")).json()
        assert detail["tokens"]["color"]["brand-600"] == "#0d9488"
        assert "Pill.tsx" in detail["files_content"]

        hits = (
            await client.post(
                "/api/kb/search",
                json={"query": "kpi stat tile", "library": f"ds:{created['id']}", "mode": "hybrid"},
            )
        ).json()
        assert hits[0]["component"] == "StatCard"

        bad = await client.post(
            "/api/design-systems",
            files=[("tokens", ("tokens.json", b'{"color": {"x": "nope"}}', "application/json"))],
        )
        assert bad.status_code == 422 and "Invalid color" in bad.json()["detail"]
        bad = await client.post(
            "/api/design-systems",
            files=[
                ("tokens", ("tokens.json", b'{"color": {"x": "#fff"}}', "application/json")),
                (
                    "components",
                    ("A.tsx", b'import x from "axios"\nexport function A(){}', "text/plain"),
                ),
            ],
        )
        assert bad.status_code == 422 and "axios" in bad.json()["detail"]

        assert (await client.delete(f"/api/design-systems/{created['id']}")).status_code == 204
        assert (await client.get(f"/api/design-systems/{created['id']}")).status_code == 404


async def test_design_system_endpoints_report_when_unavailable(settings):  # noqa: F811
    app = build_app(settings, FakeProvider(), FakeRenderer())
    app.state.knowledge = Knowledge()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        assert (await client.get("/api/design-systems")).json() == []
        res = await client.post(
            "/api/design-systems", files=[("tokens", ("t.json", b"{}", "application/json"))]
        )
        assert res.status_code == 503
        assert (await client.post("/api/runs/" + "a" * 32 + "/example")).status_code == 503


# --- the agent loop with a design system and examples --------------------------------------


async def run_with(settings, **knowledge):  # noqa: F811
    provider = FakeProvider(critiques=[0.95])
    renderer = FakeRenderer(scores=[(0.95, 0.97)])
    app = build_app(settings, provider, renderer)
    app.state.knowledge = Knowledge(**knowledge)
    form = {"design_system_id": "abc123def456"} if knowledge.get("design_systems") else {}
    res = await start_run(app, **form)
    assert res.status_code == 201, res.text
    run_id = res.json()["run_id"]
    await wait_for_tasks(app)
    return app, run_id, provider, renderer


async def test_design_system_reaches_the_prompts_and_every_render(settings):  # noqa: F811
    rag = FakeRag()
    app, run_id, provider, renderer = await run_with(
        settings, rag=rag, design_systems=FakeDesignSystems(acme())
    )
    events = app.state.bus.history(run_id)
    assert app.state.store.load_record(run_id).design_system_id == "abc123def456"
    started = next(e.data for e in events if e.type == "run_started")
    assert started["design_system"] == {"id": "abc123def456", "name": "Acme"}

    tokens = next(e.data for e in events if e.type == "tokens")
    assert tokens["design_system"]["name"] == "Acme"
    assert any(m["token"] == "surface" for m in tokens["mapping"])  # white background
    assert app.state.store.load_json(run_id, "tokens.json") == tokens
    assert rag.design_systems[0].id == "abc123def456"

    prompt = provider.prompts["generate"][0]
    assert '## Design system: "Acme"' in prompt and "- brand: 50 #f0fdfa" in prompt
    assert "token classes (`bg-brand-600`, `rounded-card`)" in prompt  # styling rule for a DS
    assert "use arbitrary values for exact colors" not in prompt.lower()

    files, _ = renderer.requests[0]
    assert set(files) == {"App.tsx", "ds/Pill.tsx", "ds/PlanCard.tsx", "ds/StatCard.tsx"}
    assert "--color-brand-600: #0d9488;" in renderer.theme_css[0]
    # The saved code is only the generated file; the design system is mounted per render.
    assert set(app.state.store.load_json(run_id, "files.json")) == {"App.tsx"}

    scored = next(e.data for e in events if e.type == "scored")
    assert scored["token_usage"]["total"] >= 0 and "adherence" in scored["token_usage"]


async def test_without_a_design_system_the_prompt_has_measured_colors(settings):  # noqa: F811
    app, run_id, provider, renderer = await run_with(settings, rag=FakeRag())
    prompt = provider.prompts["generate"][0]
    assert "Colors measured from the screenshot's pixels" in prompt
    assert "Design system" not in prompt
    assert "Use arbitrary values for exact colors" in prompt
    assert renderer.theme_css == [None]
    scored = next(e.data for e in app.state.bus.history(run_id) if e.type == "scored")
    assert scored["token_usage"] is None


async def test_unknown_design_system_is_rejected(settings):  # noqa: F811
    app = build_app(settings, FakeProvider(), FakeRenderer())
    app.state.knowledge = Knowledge(design_systems=FakeDesignSystems())
    res = await start_run(app, design_system_id="000000000000")
    assert res.status_code == 404


async def test_similar_examples_reach_the_generate_prompt(settings):  # noqa: F811
    example = Example(
        run_id="e" * 32,
        similarity=0.91,
        image_similarity=0.93,
        text_similarity=0.86,
        score=0.9,
        page_type="pricing page",
        summary="Three pricing cards.",
        files={"App.tsx": "export default function App() { return <main>EXAMPLE_MARKER</main> }"},
        design_system_id=None,
        created_at=datetime.now().astimezone(),
    )
    examples = FakeExamples([example])
    # Works without the component knowledge base too.
    app, run_id, provider, _ = await run_with(settings, examples=examples)
    _, k, exclude = examples.queries[0]
    assert k == 2 and exclude == run_id

    retrieved = next(e.data for e in app.state.bus.history(run_id) if e.type == "retrieved")
    assert retrieved["retrieved"]["examples"][0]["run_id"] == "e" * 32
    assert retrieved["retrieved"]["components"] == []
    prompt = provider.prompts["generate"][0]
    assert "## Similar past designs" in prompt and "EXAMPLE_MARKER" in prompt
    assert 'only from "react"' in prompt  # still plain Tailwind: no UI library without RAG
    retrieve = next(
        e.data
        for e in app.state.bus.history(run_id)
        if e.type == "step_finished" and e.data["step"] == "retrieve"
    )
    assert "1 example(s)" in retrieve["summary"]


@needs_db
async def test_save_a_finished_run_as_an_example(pool, settings):  # noqa: F811
    p, schema = pool
    store = ExampleStore(p, FakeImageEmbedder(), FakeEmbedder(), schema=schema)
    await store.ensure_schema()
    app, run_id, _, _ = await run_with(settings, examples=store)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        assert (await client.get(f"/api/runs/{run_id}")).json()["saved_as_example"] is False
        res = await client.post(f"/api/runs/{run_id}/example")
        assert res.status_code == 201, res.text
        assert (await client.get(f"/api/runs/{run_id}")).json()["saved_as_example"] is True
        listed = (await client.get("/api/examples")).json()
        assert [e["run_id"] for e in listed["examples"]] == [run_id]
        assert (await client.post("/api/runs/" + "f" * 32 + "/example")).status_code == 404
        assert (await client.delete(f"/api/examples/{run_id}")).status_code == 204
    saved = json.dumps(await store.list())
    assert run_id not in saved
