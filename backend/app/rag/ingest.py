"""Loads the knowledge base into pgvector. Idempotent: only new or changed chunks (by content
hash and embedding model) are embedded; chunks that no longer exist are deleted.

    uv run python -m app.rag.ingest                 # everything in data/kb
    uv run python -m app.rag.ingest --only shadcn   # one library
    uv run python -m app.rag.ingest --rebuild       # drop the table first (model change)
"""

import argparse
import asyncio
import time
from dataclasses import dataclass
from pathlib import Path

from app.core.config import get_settings
from app.rag.chunking import Chunk, load_kb
from app.rag.embeddings import Embedder, FastEmbedder
from app.rag.store import ChunkStore, open_pool

BATCH = 128


@dataclass
class IngestReport:
    total: int
    embedded: int
    unchanged: int
    deleted: int
    seconds: float

    def __str__(self) -> str:
        return (
            f"{self.total} chunks: {self.embedded} embedded, {self.unchanged} unchanged, "
            f"{self.deleted} deleted ({self.seconds:.1f} s)"
        )


async def ingest(
    store: ChunkStore,
    embedder: Embedder,
    chunks: list[Chunk],
    *,
    libraries: set[str] | None = None,
    progress=print,  # noqa: ANN001 - any callable taking a string
) -> IngestReport:
    t0 = time.perf_counter()
    await store.ensure_schema(embedder.dim)
    stored = await store.hashes()

    changed = [c for c in chunks if stored.get(c.id) != (c.content_hash, embedder.name)]
    for start in range(0, len(changed), BATCH):
        batch = changed[start : start + BATCH]
        texts = [f"{c.title}\n{c.content}" for c in batch]
        embeddings = await asyncio.to_thread(embedder.embed_documents, texts)
        await store.upsert(batch, embeddings, embedder.name)
        progress(f"  embedded {min(start + BATCH, len(changed))}/{len(changed)}")

    # Stale chunks: only within the libraries being ingested, so --only never deletes others,
    # and uploaded design systems (library "ds:<id>", not in data/kb) are never touched.
    current = {c.id for c in chunks}
    scope = libraries if libraries is not None else {c.library for c in chunks}
    stale = [cid for cid in stored if cid not in current and cid.split("/", 1)[0] in scope]
    await store.delete(stale)
    return IngestReport(
        total=len(chunks),
        embedded=len(changed),
        unchanged=len(chunks) - len(changed),
        deleted=len(stale),
        seconds=time.perf_counter() - t0,
    )


async def main() -> None:
    settings = get_settings()
    parser = argparse.ArgumentParser(description="Ingest the component knowledge base")
    parser.add_argument("--kb", type=Path, default=settings.kb_dir)
    parser.add_argument("--only", action="append", help="library to ingest (repeatable)")
    parser.add_argument("--rebuild", action="store_true", help="drop and recreate the table")
    args = parser.parse_args()

    libraries = set(args.only) if args.only else None
    chunks = load_kb(args.kb, libraries)
    print(f"Loaded {len(chunks)} chunks from {args.kb}")

    embedder = FastEmbedder(settings.embed_model, settings.models_dir)
    pool = open_pool(settings.database_url)
    await pool.open()
    try:
        store = ChunkStore(pool)
        if args.rebuild:
            await store.drop()
        print(f"Embedding with {embedder.name} ({embedder.dim} dims)…")
        report = await ingest(store, embedder, chunks, libraries=libraries)
        print(report)
        if args.rebuild:
            from app.designsys.service import DesignSystemService

            designs = DesignSystemService(pool, store, embedder)
            await designs.ensure_schema()
            print(f"Re-indexed design systems: {await designs.reindex_all()} chunks")
    finally:
        await pool.close()


if __name__ == "__main__":
    asyncio.run(main())
