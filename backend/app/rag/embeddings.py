"""Text embeddings and reranking behind small interfaces, so tests use deterministic fakes and
the models can be swapped from config. The default implementations run locally on CPU with
fastembed (ONNX Runtime): no API calls, no per-query cost, nothing leaves the machine."""

import asyncio
import threading
from pathlib import Path
from typing import Protocol


class Embedder(Protocol):
    name: str
    dim: int

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...
    def embed_query(self, text: str) -> list[float]: ...


class Reranker(Protocol):
    name: str

    def score(self, query: str, documents: list[str]) -> list[float]: ...


class FastEmbedder:
    """fastembed TextEmbedding, loaded on first use (the first call downloads the model)."""

    def __init__(self, model: str, cache_dir: Path, dim: int | None = None):
        self.name = model
        self._cache_dir = cache_dir
        self._model = None
        self._lock = threading.Lock()
        self.dim = dim or self._known_dim(model)

    @staticmethod
    def _known_dim(model: str) -> int:
        from fastembed import TextEmbedding

        for m in TextEmbedding.list_supported_models():
            if m["model"] == model:
                return int(m["dim"])
        raise ValueError(f"Unknown embedding model: {model}")

    def _load(self):
        with self._lock:
            if self._model is None:
                from fastembed import TextEmbedding

                self._cache_dir.mkdir(parents=True, exist_ok=True)
                self._model = TextEmbedding(self.name, cache_dir=str(self._cache_dir))
        return self._model

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [v.tolist() for v in self._load().passage_embed(texts, batch_size=64)]

    def embed_query(self, text: str) -> list[float]:
        return next(iter(self._load().query_embed(text))).tolist()


class FastReranker:
    """fastembed cross-encoder: scores (query, document) pairs jointly, which is slower than
    vector search but much better at ordering a short candidate list."""

    def __init__(self, model: str, cache_dir: Path):
        self.name = model
        self._cache_dir = cache_dir
        self._model = None
        self._lock = threading.Lock()

    def _load(self):
        with self._lock:
            if self._model is None:
                from fastembed.rerank.cross_encoder import TextCrossEncoder

                self._cache_dir.mkdir(parents=True, exist_ok=True)
                self._model = TextCrossEncoder(self.name, cache_dir=str(self._cache_dir))
        return self._model

    def score(self, query: str, documents: list[str]) -> list[float]:
        if not documents:
            return []
        return [float(s) for s in self._load().rerank(query, documents, batch_size=32)]


async def warm_up(embedder: Embedder, reranker: Reranker | None) -> None:
    """Loads (and on first start downloads) the models in a thread, off the event loop."""
    await asyncio.to_thread(embedder.embed_query, "warm up")
    if reranker is not None:
        await asyncio.to_thread(reranker.score, "warm up", ["warm up"])
