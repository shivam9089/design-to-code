"""Opens everything that lives in Postgres + local models at app startup, or explains why each
part is off: component-doc RAG, design systems and saved examples (past generations).

They share one connection pool, one text embedder and one reranker."""

import asyncio
import logging
from contextlib import AsyncExitStack
from dataclasses import dataclass, field

import psycopg

from app.agent.checkpoint import _postgres_reachable
from app.core.config import Settings
from app.designsys.service import DesignSystemService
from app.rag.embeddings import Embedder, FastEmbedder, FastReranker, Reranker
from app.rag.examples import ExampleStore, FastImageEmbedder
from app.rag.retrieval import RagService
from app.rag.search import HybridSearch
from app.rag.store import ChunkStore, SchemaMismatchError, open_pool

log = logging.getLogger(__name__)


@dataclass
class Knowledge:
    rag: RagService | None = None
    design_systems: DesignSystemService | None = None
    examples: ExampleStore | None = None
    search: HybridSearch | None = None
    status: dict[str, str] = field(
        default_factory=lambda: {"rag": "off", "design_systems": "off", "examples": "off"}
    )


def _log_failure(what: str):  # noqa: ANN202
    return lambda t: (
        t.cancelled() or t.exception() is None or log.error("%s failed: %s", what, t.exception())
    )


async def _warm_up(embedder: Embedder, reranker: Reranker | None, image) -> None:  # noqa: ANN001
    await asyncio.to_thread(embedder.embed_query, "warm up")
    if reranker is not None:
        await asyncio.to_thread(reranker.score, "warm up", ["warm up"])
    if image is not None:
        await asyncio.to_thread(image._load)


async def open_knowledge(
    settings: Settings, stack: AsyncExitStack, *, schema: str = "public"
) -> Knowledge:
    """RAG "auto" turns on only when the component knowledge base is ingested; "on" makes a
    missing database or knowledge base a startup error. Design systems and examples only need
    Postgres."""
    k = Knowledge()
    wants_db = settings.rag != "off" or settings.examples != "off"
    if not wants_db and not settings.design_systems:
        return k

    # A single quick connection first: the pool would keep retrying until its timeout.
    pool = open_pool(settings.database_url)
    try:
        if not await _postgres_reachable(settings.database_url):
            raise OSError("connection failed")
        await pool.open(wait=True, timeout=5)
    except (psycopg.Error, TimeoutError, OSError) as e:
        await pool.close()
        if settings.rag == "on":
            raise RuntimeError(f"RAG=on but Postgres is not reachable: {e}") from e
        log.warning("Postgres is not reachable: RAG, design systems and examples are off.")
        k.status = {
            "rag": "off" if settings.rag == "off" else "off: no database",
            "design_systems": "off: no database",
            "examples": "off: no database",
        }
        return k
    stack.push_async_callback(pool.close)

    embedder = FastEmbedder(settings.embed_model, settings.models_dir)
    reranker = FastReranker(settings.rerank_model, settings.models_dir)
    store = ChunkStore(pool, schema=schema)
    dim = await store.embedding_dim()
    if dim is not None and dim != embedder.dim:
        raise RuntimeError(
            f"The knowledge base was embedded with a different model than {embedder.name}; "
            "re-ingest with --rebuild."
        )
    k.search = HybridSearch(store, embedder, reranker)

    # Component docs (shadcn/ui + lucide), ingested by `python -m app.rag.ingest`.
    if settings.rag != "off":
        count = await store.count("shadcn") + await store.count("lucide")
        if count == 0:
            message = "knowledge base not ingested (run: uv run python -m app.rag.ingest)"
            if settings.rag == "on":
                raise RuntimeError(f"RAG=on but the {message}")
            log.warning("RAG is off: %s", message)
            k.status["rag"] = "off: not ingested"
        else:
            k.rag = RagService(store, k.search, budget_chars=settings.rag_context_chars)
            k.status["rag"] = f"on ({count} chunks)"

    if settings.design_systems:
        try:
            k.design_systems = DesignSystemService(pool, store, embedder, schema=schema)
            await k.design_systems.ensure_schema()
            k.status["design_systems"] = f"on ({len(await k.design_systems.list())})"
        except SchemaMismatchError as e:
            raise RuntimeError(str(e)) from e

    image = None
    if settings.examples != "off":
        image = FastImageEmbedder(settings.image_embed_model, settings.models_dir)
        k.examples = ExampleStore(
            pool,
            image,
            embedder,
            schema=schema,
            min_score=settings.example_min_score,
            min_similarity=settings.example_min_similarity,
        )
        await k.examples.ensure_schema()
        saved = await k.examples.count()
        k.status["examples"] = f"on ({saved} saved)"
        if saved == 0:
            image = None  # the CLIP model loads when the first example is saved

    if not (k.rag or k.design_systems or k.examples):
        return k
    # Load (or download) the models in the background so startup stays fast.
    task = asyncio.create_task(_warm_up(embedder, reranker if k.rag else None, image))
    task.add_done_callback(_log_failure("Model warm-up"))
    stack.callback(task.cancel)
    log.info("Knowledge: %s", ", ".join(f"{n} {s}" for n, s in k.status.items()))
    return k
