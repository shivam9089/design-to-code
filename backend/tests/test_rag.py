"""RAG: chunking, ingestion, hybrid search and retrieval (app/rag).

Search tests run against the compose Postgres in a throwaway schema, with deterministic fake
embeddings and reranker; they are skipped when Postgres is not running."""

import asyncio
import json
import uuid
from contextlib import AsyncExitStack
from pathlib import Path

import pytest

from app.agent.checkpoint import _postgres_reachable
from app.agent.schemas import LayoutAnalysis
from app.core.config import Settings
from app.rag.chunking import Chunk, load_kb, markdown_chunks
from app.rag.ingest import ingest
from app.rag.retrieval import RagService, build_queries
from app.rag.search import HybridSearch, rrf
from app.rag.service import open_knowledge
from app.rag.store import ChunkStore, Row, SchemaMismatchError, open_pool
from tests.fakes import FakeEmbedder, FakeReranker, sample_analysis

DB = Settings(_env_file=None).database_url
POSTGRES_UP = asyncio.run(_postgres_reachable(DB))
needs_db = pytest.mark.skipif(not POSTGRES_UP, reason="Postgres is not running")
REPO_KB = Path(__file__).resolve().parents[2] / "data" / "kb"

DOC = """---
library: shadcn
component: {name}
---
# {title}

{description}

## Usage

```tsx
import {{ {title} }} from "@/components/ui/{name}"
```

## Source

```tsx
export function {title}() {{ return <div className="{classes}" /> }}
```

## Example: {name}-demo

```tsx
<{title}>{example}</{title}>
```
"""

COMPONENTS = {
    "switch": ("Switch", "On off toggle switch with a sliding knob", "rounded-full", "Yearly"),
    "badge": ("Badge", "Small rounded pill label for a status or tag", "rounded-md", "New"),
    "card": ("Card", "Bordered container with header content and footer", "rounded-xl", "Plan"),
}
ICONS = [
    {"name": "Check", "kebab": "check", "tags": ["done", "tick", "mark", "complete"]},
    {"name": "ShoppingCart", "kebab": "shopping-cart", "tags": ["cart", "basket", "buy"]},
    {"name": "Search", "kebab": "search", "tags": ["magnifying glass", "find", "lookup"]},
]


def write_kb(root: Path, components=COMPONENTS, icons=ICONS) -> Path:
    (root / "shadcn").mkdir(parents=True, exist_ok=True)
    (root / "lucide").mkdir(parents=True, exist_ok=True)
    for name, (title, description, classes, example) in components.items():
        (root / "shadcn" / f"{name}.md").write_text(
            DOC.format(
                name=name, title=title, description=description, classes=classes, example=example
            )
        )
    (root / "lucide" / "icons.json").write_text(json.dumps(icons))
    return root


# --- chunking ------------------------------------------------------------------------------


def test_markdown_is_split_into_self_contained_sections(tmp_path):
    kb = write_kb(tmp_path)
    chunks = markdown_chunks(kb / "shadcn" / "switch.md")
    assert [c.id for c in chunks] == [
        "shadcn/switch#usage",
        "shadcn/switch#source",
        "shadcn/switch#example-switch-demo",
    ]
    assert [c.section for c in chunks] == ["usage", "source", "example"]
    assert all(c.content.startswith("On off toggle switch") for c in chunks)
    assert chunks[0].title == "Switch (shadcn): Usage"


def test_icons_become_one_chunk_each(tmp_path):
    chunks = load_kb(write_kb(tmp_path), {"lucide"})
    assert [c.id for c in chunks] == ["lucide/check", "lucide/shopping-cart", "lucide/search"]
    assert chunks[1].component == "ShoppingCart" and "basket" in chunks[1].content


def test_content_hash_changes_with_content():
    a = Chunk("x", "shadcn", "x", "usage", "X", "one")
    b = Chunk("x", "shadcn", "x", "usage", "X", "two")
    assert a.content_hash != b.content_hash


@pytest.mark.skipif(not REPO_KB.exists(), reason="data/kb not generated")
def test_repo_knowledge_base_loads():
    chunks = load_kb(REPO_KB)
    components = {c.component for c in chunks if c.library == "shadcn"}
    assert {"button", "card", "badge", "switch", "tabs", "input"} <= components
    # Every component has a usage and a source chunk; icons are indexed by export name.
    for name in components:
        ids = {c.id for c in chunks if c.component == name}
        assert {f"shadcn/{name}#usage", f"shadcn/{name}#source"} <= ids
    assert any(c.id == "lucide/check" and c.component == "Check" for c in chunks)


# --- fusion --------------------------------------------------------------------------------


def _row(id_: str) -> Row:
    return Row(id_, "shadcn", id_, "usage", id_, id_, 0.0)


def test_rrf_rewards_documents_both_retrievers_found():
    fused = rrf({"vector": [_row("a"), _row("b")], "text": [_row("b"), _row("c")]})
    assert [h.id for h in fused] == ["b", "a", "c"]
    assert fused[0].ranks == {"vector": 2, "text": 1}
    assert fused[0].score == pytest.approx(1 / 62 + 1 / 61)


def test_queries_come_from_components_and_icons():
    analysis = sample_analysis().model_copy(
        update={"icons": ["check mark", "Check mark", "shopping cart"]}
    )
    analysis.sections[0].components = ["pricing card", "Pricing card", "toggle switch"]
    queries = [(q.kind, q.text) for q in build_queries(analysis)]
    assert queries == [
        ("component", "pricing card"),
        ("component", "toggle switch"),
        ("icon", "check mark"),
        ("icon", "shopping cart"),
    ]


# --- Postgres ------------------------------------------------------------------------------


@pytest.fixture
async def store():
    schema = f"test_rag_{uuid.uuid4().hex[:8]}"
    pool = open_pool(DB)
    await pool.open()
    try:
        yield ChunkStore(pool, schema=schema)
    finally:
        async with pool.connection() as conn:
            await conn.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await pool.close()


@needs_db
async def test_ingest_is_incremental(store, tmp_path):
    kb = write_kb(tmp_path)
    embedder = FakeEmbedder()
    first = await ingest(store, embedder, load_kb(kb), progress=lambda _: None)
    assert (first.total, first.embedded, first.deleted) == (12, 12, 0)

    again = await ingest(store, embedder, load_kb(kb), progress=lambda _: None)
    assert (again.embedded, again.unchanged) == (0, 12)

    # Change one component, remove another: only those chunks are touched.
    changed = dict(COMPONENTS)
    changed["badge"] = ("Badge", "Pill label, updated", "rounded-md", "New")
    del changed["card"]
    for f in (kb / "shadcn").glob("*.md"):
        f.unlink()
    write_kb(kb, changed)
    third = await ingest(store, embedder, load_kb(kb), progress=lambda _: None)
    assert (third.embedded, third.deleted) == (3, 3)
    assert await store.count() == 9


@needs_db
async def test_ingesting_one_library_leaves_the_others(store, tmp_path):
    kb = write_kb(tmp_path)
    await ingest(store, FakeEmbedder(), load_kb(kb), progress=lambda _: None)
    report = await ingest(
        store,
        FakeEmbedder(),
        load_kb(kb, {"lucide"}),
        libraries={"lucide"},
        progress=lambda _: None,
    )
    assert report.deleted == 0
    assert await store.count("shadcn") == 9


@needs_db
async def test_embedding_size_change_needs_a_rebuild(store, tmp_path):
    await ingest(store, FakeEmbedder(), load_kb(write_kb(tmp_path)), progress=lambda _: None)
    bigger = FakeEmbedder()
    bigger.dim = 512
    with pytest.raises(SchemaMismatchError):
        await store.ensure_schema(bigger.dim)


@needs_db
@pytest.mark.parametrize("mode", ["vector", "text", "hybrid", "rerank"])
async def test_search_modes_find_the_matching_component(store, tmp_path, mode):
    await ingest(store, FakeEmbedder(), load_kb(write_kb(tmp_path)), progress=lambda _: None)
    search = HybridSearch(store, FakeEmbedder(), FakeReranker())
    hits = await search.search("rounded pill label", k=3, libraries=["shadcn"], mode=mode)
    assert hits and hits[0].component == "badge"
    assert all(h.library == "shadcn" for h in hits)


@needs_db
async def test_library_filter_and_icon_search(store, tmp_path):
    await ingest(store, FakeEmbedder(), load_kb(write_kb(tmp_path)), progress=lambda _: None)
    search = HybridSearch(store, FakeEmbedder(), FakeReranker())
    hits = await search.search("magnifying glass", k=2, libraries=["lucide"])
    assert hits[0].component == "Search"
    assert {"vector", "text"} & set(hits[0].ranks)


@needs_db
async def test_retrieve_assembles_docs_and_icons_within_budget(store, tmp_path):
    await ingest(store, FakeEmbedder(), load_kb(write_kb(tmp_path)), progress=lambda _: None)
    service = RagService(
        store, HybridSearch(store, FakeEmbedder(), FakeReranker()), budget_chars=4000
    )
    analysis: LayoutAnalysis = sample_analysis().model_copy(update={"icons": ["tick mark"]})
    analysis.sections[0].components = ["status pill label", "monthly toggle switch"]

    result = await service.retrieve(analysis)

    assert [c["name"] for c in result["components"]] == ["badge", "switch"] or [
        c["name"] for c in result["components"]
    ] == ["switch", "badge"]
    assert result["icons"] == [{"query": "tick mark", "names": ["Check"]}]
    context = result["context"]
    assert "badge, card, switch" in context  # the installed-components catalog
    assert 'import { Switch } from "@/components/ui/switch"' in context
    assert "rounded-full" in context  # the source section (default classes)
    assert '"tick mark": Check' in context
    assert result["chars"] == len(context) <= 4000

    tight = RagService(store, service.search, budget_chars=600)
    small = await tight.retrieve(analysis)
    assert small["chars"] <= 600 and "rounded-full" not in small["context"]


@needs_db
async def test_irrelevant_queries_choose_no_component(store, tmp_path):
    await ingest(store, FakeEmbedder(), load_kb(write_kb(tmp_path)), progress=lambda _: None)
    service = RagService(
        store, HybridSearch(store, FakeEmbedder(), FakeReranker()), budget_chars=4000
    )
    analysis = sample_analysis()
    analysis.sections[0].components = ["zzz qqq"]
    result = await service.retrieve(analysis.model_copy(update={"icons": []}))
    assert result["components"] == []
    assert "Retrieved component docs" not in result["context"]


# --- startup -------------------------------------------------------------------------------

UNREACHABLE = "postgresql://d2c:d2c@127.0.0.1:1/d2c"


async def test_rag_can_be_turned_off():
    async with AsyncExitStack() as stack:
        k = await open_knowledge(
            Settings(_env_file=None, rag="off", examples="off", design_systems=False), stack
        )
        assert k.rag is None and k.status["rag"] == "off"


async def test_auto_turns_rag_off_without_a_database():
    async with AsyncExitStack() as stack:
        k = await open_knowledge(
            Settings(_env_file=None, rag="auto", database_url=UNREACHABLE), stack
        )
    assert k.rag is None and k.status["rag"] == "off: no database"
    assert k.design_systems is None and k.examples is None


async def test_rag_on_without_a_database_fails_startup():
    async with AsyncExitStack() as stack:
        with pytest.raises(RuntimeError, match="not reachable"):
            await open_knowledge(
                Settings(_env_file=None, rag="on", database_url=UNREACHABLE), stack
            )


@needs_db
async def test_auto_turns_rag_off_until_the_knowledge_base_is_ingested():
    async with AsyncExitStack() as stack:
        k = await open_knowledge(
            Settings(_env_file=None, rag="auto", examples="off", design_systems=False),
            stack,
            schema=f"empty_{uuid.uuid4().hex[:8]}",
        )
    assert k.rag is None and k.status["rag"] == "off: not ingested"


@needs_db
async def test_rag_starts_with_an_ingested_knowledge_base(store, tmp_path, monkeypatch):
    await ingest(store, FakeEmbedder(), load_kb(write_kb(tmp_path)), progress=lambda _: None)
    monkeypatch.setattr("app.rag.service.FastEmbedder", lambda *a, **k: FakeEmbedder())
    monkeypatch.setattr("app.rag.service.FastReranker", lambda *a, **k: FakeReranker())
    async with AsyncExitStack() as stack:
        k = await open_knowledge(
            Settings(_env_file=None, rag="on", examples="off", design_systems=False),
            stack,
            schema=store._schema,
        )
        assert k.status["rag"] == "on (12 chunks)"
        assert await k.rag.catalog() == ["badge", "card", "switch"]
