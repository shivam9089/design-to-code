"""Opens the RAG service at app startup, or explains why it is off."""

import asyncio
import logging
from contextlib import AsyncExitStack

import psycopg

from app.agent.checkpoint import _postgres_reachable
from app.core.config import Settings
from app.rag.embeddings import FastEmbedder, FastReranker, warm_up
from app.rag.retrieval import RagService
from app.rag.search import HybridSearch
from app.rag.store import ChunkStore, open_pool

log = logging.getLogger(__name__)


async def open_rag(
    settings: Settings, stack: AsyncExitStack, *, schema: str = "public"
) -> tuple[RagService | None, str]:
    """Returns the service (None when RAG is off) and a status for /api/health.

    "auto" turns RAG on only when Postgres is reachable and the knowledge base is ingested;
    "on" makes either missing piece a startup error."""
    if settings.rag == "off":
        return None, "off"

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
        log.warning("Postgres is not reachable; RAG is off (generation uses plain Tailwind).")
        return None, "off: no database"
    stack.push_async_callback(pool.close)

    store = ChunkStore(pool, schema=schema)
    count = await store.count()
    if count == 0:
        message = "knowledge base not ingested (run: uv run python -m app.rag.ingest)"
        if settings.rag == "on":
            raise RuntimeError(f"RAG=on but the {message}")
        log.warning("RAG is off: %s", message)
        return None, "off: not ingested"

    embedder = FastEmbedder(settings.embed_model, settings.models_dir)
    reranker = FastReranker(settings.rerank_model, settings.models_dir)
    if await store.embedding_dim() != embedder.dim:
        raise RuntimeError(
            f"The knowledge base was embedded with a different model than {embedder.name}; "
            "re-ingest with --rebuild."
        )
    service = RagService(
        store, HybridSearch(store, embedder, reranker), budget_chars=settings.rag_context_chars
    )

    # Load (or download) the models in the background so startup stays fast.
    task = asyncio.create_task(warm_up(embedder, reranker))
    task.add_done_callback(
        lambda t: t.cancelled()
        or t.exception() is None
        or log.error("RAG model warm-up failed: %s", t.exception())
    )
    stack.callback(task.cancel)
    log.info("RAG on: %d chunks, %s + %s", count, embedder.name, reranker.name)
    return service, f"on ({count} chunks)"
