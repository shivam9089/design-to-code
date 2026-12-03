"""Hybrid retrieval: pgvector cosine search + Postgres full-text search, merged with Reciprocal
Rank Fusion, then reordered by a cross-encoder (PLAN.md §8.2).

Vector search finds paraphrases ("on/off toggle" → Switch); keyword search finds exact names
("Badge", "ShoppingCart") that small embedding models blur. RRF merges the two rank lists
without having to calibrate their very different score scales.
"""

import asyncio
from dataclasses import dataclass, field
from typing import Literal

from app.rag.embeddings import Embedder, Reranker
from app.rag.store import ChunkStore, Row

Mode = Literal["vector", "text", "hybrid", "rerank"]
RRF_K = 60  # standard constant from the RRF paper; dampens the weight of top ranks
CANDIDATES = 20  # per retriever, and the number of fused results sent to the reranker
# The reranker sees the title, description and start of each chunk. 600 chars scored the same
# as 1500 on the labelled set (data/eval/retrieval_results.md) at a third of the latency.
RERANK_CHARS = 600


@dataclass
class Hit:
    id: str
    library: str
    component: str
    section: str
    title: str
    content: str
    score: float  # final score in the chosen mode (RRF score, or reranker logit)
    ranks: dict[str, int] = field(default_factory=dict)  # 1-based rank per retriever

    @classmethod
    def from_row(cls, row: Row, score: float) -> "Hit":
        return cls(row.id, row.library, row.component, row.section, row.title, row.content, score)


def rrf(rank_lists: dict[str, list[Row]], k: int = RRF_K) -> list[Hit]:
    """score(d) = Σ 1 / (k + rank_i(d)) over the retrievers that returned d."""
    hits: dict[str, Hit] = {}
    for name, rows in rank_lists.items():
        for rank, row in enumerate(rows, start=1):
            hit = hits.get(row.id) or Hit.from_row(row, 0.0)
            hit.score += 1.0 / (k + rank)
            hit.ranks[name] = rank
            hits[row.id] = hit
    return sorted(hits.values(), key=lambda h: (-h.score, h.id))


class HybridSearch:
    def __init__(self, store: ChunkStore, embedder: Embedder, reranker: Reranker | None):
        self.store = store
        self.embedder = embedder
        self.reranker = reranker

    async def search(
        self,
        query: str,
        *,
        k: int = 5,
        libraries: list[str] | None = None,
        mode: Mode = "rerank",
        candidates: int = CANDIDATES,
    ) -> list[Hit]:
        if mode == "rerank" and self.reranker is None:
            mode = "hybrid"

        vector_rows: list[Row] = []
        text_rows: list[Row] = []
        if mode != "text":
            embedding = await asyncio.to_thread(self.embedder.embed_query, query)
            vector_rows = await self.store.vector_search(
                embedding, limit=candidates, libraries=libraries
            )
        if mode != "vector":
            text_rows = await self.store.text_search(query, limit=candidates, libraries=libraries)

        if mode == "vector":
            return [_ranked(r, i, "vector") for i, r in enumerate(vector_rows[:k], 1)]
        if mode == "text":
            return [_ranked(r, i, "text") for i, r in enumerate(text_rows[:k], 1)]

        fused = rrf({"vector": vector_rows, "text": text_rows})
        if mode == "hybrid":
            return fused[:k]

        pool = fused[:candidates]
        docs = [f"{h.title}\n{h.content[:RERANK_CHARS]}" for h in pool]
        scores = await asyncio.to_thread(self.reranker.score, query, docs)
        for hit, score in zip(pool, scores, strict=True):
            hit.ranks["fused"] = pool.index(hit) + 1
            hit.score = score
        return sorted(pool, key=lambda h: (-h.score, h.id))[:k]


def _ranked(row: Row, rank: int, name: str) -> Hit:
    hit = Hit.from_row(row, row.score)
    hit.ranks[name] = rank
    return hit
