"""Past generations as few-shot examples (PLAN.md §8.1, `generations` collection).

A finished run the user saves ("Save as example"; Phase 6 approval will do the same) is stored
with a CLIP embedding of its screenshot and a text embedding of its analysis summary. A new run
looks up the most similar saved runs and gets their final code as an example of the expected
output, so the agent reuses structure and conventions that already worked.

similarity = 0.7 × image cosine (CLIP) + 0.3 × analysis-text cosine. Only examples that scored
at least `min_score` and are at least `min_similarity` alike are used.
"""

import asyncio
import io
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

from psycopg import sql
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from app.agent.schemas import LayoutAnalysis
from app.rag.embeddings import Embedder

if TYPE_CHECKING:
    from app.runs.store import RunStore

TABLE = "generations"
IMAGE_WEIGHT = 0.7
MAX_EXAMPLE_CHARS = 9_000  # code of one example in the prompt (~2.5k tokens)


class ImageEmbedder(Protocol):
    name: str
    dim: int

    def embed_image(self, png: bytes) -> list[float]: ...


class FastImageEmbedder:
    """fastembed CLIP vision encoder (ONNX, CPU), loaded on first use."""

    def __init__(self, model: str, cache_dir: Path):
        from fastembed import ImageEmbedding

        self.name = model
        self._cache_dir = cache_dir
        self._model = None
        self._lock = threading.Lock()
        dims = {m["model"]: int(m["dim"]) for m in ImageEmbedding.list_supported_models()}
        if model not in dims:
            raise ValueError(f"Unknown image embedding model: {model}")
        self.dim = dims[model]

    def _load(self):
        with self._lock:
            if self._model is None:
                from fastembed import ImageEmbedding

                self._cache_dir.mkdir(parents=True, exist_ok=True)
                self._model = ImageEmbedding(self.name, cache_dir=str(self._cache_dir))
        return self._model

    def embed_image(self, png: bytes) -> list[float]:
        from PIL import Image

        with Image.open(io.BytesIO(png)) as img:
            rgb = img.convert("RGB")
            return next(iter(self._load().embed([rgb]))).tolist()


def analysis_text(analysis: LayoutAnalysis) -> str:
    """What the text embedding sees: page type, summary and the section/component names."""
    sections = "; ".join(f"{s.name}: {', '.join(s.components)}" for s in analysis.sections)
    return f"{analysis.page_type}. {analysis.summary} Sections: {sections}"


@dataclass
class Example:
    run_id: str
    similarity: float
    image_similarity: float
    text_similarity: float
    score: float
    page_type: str
    summary: str
    files: dict[str, str]
    design_system_id: str | None
    created_at: datetime

    def info(self) -> dict[str, Any]:
        """What the UI and the run's retrieved.json show (no code)."""
        return {
            "run_id": self.run_id,
            "similarity": round(self.similarity, 3),
            "image_similarity": round(self.image_similarity, 3),
            "text_similarity": round(self.text_similarity, 3),
            "score": round(self.score, 3),
            "page_type": self.page_type,
            "summary": self.summary,
            "design_system_id": self.design_system_id,
        }


class ExampleStore:
    def __init__(
        self,
        pool: AsyncConnectionPool,
        image_embedder: ImageEmbedder,
        text_embedder: Embedder,
        *,
        schema: str = "public",
        min_score: float = 0.85,
        min_similarity: float = 0.75,
    ):
        self.pool = pool
        self.image_embedder = image_embedder
        self.text_embedder = text_embedder
        self.min_score = min_score
        self.min_similarity = min_similarity
        self._t = sql.Identifier(schema, TABLE)
        self._schema = schema

    async def ensure_schema(self) -> None:
        async with self.pool.connection() as conn:
            await conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
            await conn.execute(
                sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(self._schema))
            )
            await conn.execute(
                sql.SQL(
                    """CREATE TABLE IF NOT EXISTS {t} (
                        run_id text PRIMARY KEY,
                        image_model text NOT NULL,
                        image_embedding vector({idim}) NOT NULL,
                        text_model text NOT NULL,
                        text_embedding vector({tdim}) NOT NULL,
                        page_type text NOT NULL,
                        summary text NOT NULL,
                        files jsonb NOT NULL,
                        score real NOT NULL,
                        design_system_id text,
                        provider text NOT NULL,
                        model text NOT NULL,
                        created_at timestamptz NOT NULL DEFAULT now()
                    )"""
                ).format(
                    t=self._t,
                    idim=sql.Literal(self.image_embedder.dim),
                    tdim=sql.Literal(self.text_embedder.dim),
                )
            )

    async def save(
        self,
        *,
        run_id: str,
        image_png: bytes,
        analysis: LayoutAnalysis,
        files: dict[str, str],
        score: float,
        design_system_id: str | None,
        provider: str,
        model: str,
    ) -> None:
        import numpy as np

        image_vec, text_vec = await asyncio.gather(
            asyncio.to_thread(self.image_embedder.embed_image, image_png),
            asyncio.to_thread(self.text_embedder.embed_query, analysis_text(analysis)),
        )
        async with self.pool.connection() as conn:
            await conn.execute(
                sql.SQL(
                    """INSERT INTO {t} (run_id, image_model, image_embedding, text_model,
                         text_embedding, page_type, summary, files, score, design_system_id,
                         provider, model)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                       ON CONFLICT (run_id) DO UPDATE SET
                         image_model = EXCLUDED.image_model,
                         image_embedding = EXCLUDED.image_embedding,
                         text_model = EXCLUDED.text_model,
                         text_embedding = EXCLUDED.text_embedding,
                         page_type = EXCLUDED.page_type, summary = EXCLUDED.summary,
                         files = EXCLUDED.files, score = EXCLUDED.score,
                         design_system_id = EXCLUDED.design_system_id,
                         provider = EXCLUDED.provider, model = EXCLUDED.model"""
                ).format(t=self._t),
                (
                    run_id,
                    self.image_embedder.name,
                    np.asarray(image_vec, dtype=np.float32),
                    self.text_embedder.name,
                    np.asarray(text_vec, dtype=np.float32),
                    analysis.page_type,
                    analysis.summary,
                    Jsonb(files),
                    score,
                    design_system_id,
                    provider,
                    model,
                ),
            )

    async def similar(
        self,
        image_png: bytes,
        analysis: LayoutAnalysis,
        *,
        k: int = 2,
        exclude_run_id: str | None = None,
        apply_thresholds: bool = True,
    ) -> list[Example]:
        import numpy as np

        image_vec, text_vec = await asyncio.gather(
            asyncio.to_thread(self.image_embedder.embed_image, image_png),
            asyncio.to_thread(self.text_embedder.embed_query, analysis_text(analysis)),
        )
        min_score = self.min_score if apply_thresholds else -1.0
        min_sim = self.min_similarity if apply_thresholds else -1.0
        query = sql.SQL(
            """WITH s AS (
                 SELECT run_id, page_type, summary, files, score, design_system_id, created_at,
                        1 - (image_embedding <=> %(img)s) AS image_sim,
                        1 - (text_embedding <=> %(txt)s) AS text_sim
                 FROM {t}
                 WHERE run_id IS DISTINCT FROM %(exclude)s AND score >= %(min_score)s
                   AND image_model = %(image_model)s AND text_model = %(text_model)s
               )
               SELECT *, %(w)s * image_sim + (1 - %(w)s) * text_sim AS sim FROM s
               WHERE %(w)s * image_sim + (1 - %(w)s) * text_sim >= %(min_sim)s
               ORDER BY sim DESC LIMIT %(k)s"""
        ).format(t=self._t)
        async with self.pool.connection() as conn:
            cur = await conn.execute(
                query,
                {
                    "img": np.asarray(image_vec, dtype=np.float32),
                    "txt": np.asarray(text_vec, dtype=np.float32),
                    "exclude": exclude_run_id,
                    "min_score": min_score,
                    "min_sim": min_sim,
                    "image_model": self.image_embedder.name,
                    "text_model": self.text_embedder.name,
                    "w": IMAGE_WEIGHT,
                    "k": k,
                },
            )
            rows = await cur.fetchall()
        return [
            Example(
                run_id=r[0],
                page_type=r[1],
                summary=r[2],
                files=dict(r[3]),
                score=float(r[4]),
                design_system_id=r[5],
                created_at=r[6],
                image_similarity=float(r[7]),
                text_similarity=float(r[8]),
                similarity=float(r[9]),
            )
            for r in rows
        ]

    async def list(self) -> list[dict[str, Any]]:
        async with self.pool.connection() as conn:
            cur = await conn.execute(
                sql.SQL(
                    """SELECT run_id, page_type, summary, score, design_system_id, provider,
                              model, created_at
                       FROM {} ORDER BY created_at DESC"""
                ).format(self._t)
            )
            cols = [
                "run_id",
                "page_type",
                "summary",
                "score",
                "design_system_id",
                "provider",
                "model",
                "created_at",
            ]
            out = [dict(zip(cols, r, strict=True)) for r in await cur.fetchall()]
        for row in out:
            row["created_at"] = row["created_at"].isoformat()
            row["score"] = round(float(row["score"]), 3)
        return out

    async def has(self, run_id: str) -> bool:
        async with self.pool.connection() as conn:
            cur = await conn.execute(
                sql.SQL("SELECT 1 FROM {} WHERE run_id = %s").format(self._t), (run_id,)
            )
            return await cur.fetchone() is not None

    async def delete(self, run_id: str) -> bool:
        async with self.pool.connection() as conn:
            cur = await conn.execute(
                sql.SQL("DELETE FROM {} WHERE run_id = %s").format(self._t), (run_id,)
            )
            return cur.rowcount > 0

    async def count(self) -> int:
        async with self.pool.connection() as conn:
            cur = await conn.execute(sql.SQL("SELECT count(*) FROM {}").format(self._t))
            return int((await cur.fetchone())[0])


async def save_run(
    examples: "ExampleStore",
    store: "RunStore",
    run_id: str,
    *,
    score: float,
    files: dict[str, str],
    design_system_id: str | None,
    provider: str,
    model: str,
) -> str | None:
    """Saves a run's final version as an example. Returns a note when it is saved but too low
    scoring to be used. Raises ValueError when the run lacks what an example needs."""
    analysis = store.load_json(run_id, "analysis.json")
    image = store.load_bytes(run_id, "reference.png")
    if not analysis or image is None or not files:
        raise ValueError("The run has no scored version to save.")
    await examples.save(
        run_id=run_id,
        image_png=image,
        analysis=LayoutAnalysis.model_validate(analysis),
        files=files,
        score=score,
        design_system_id=design_system_id,
        provider=provider,
        model=model,
    )
    if score >= examples.min_score:
        return None
    return (
        f"Saved, but runs are only used as examples from a score of "
        f"{round(examples.min_score * 100)}% (this one: {round(score * 100)}%)."
    )


def examples_context(examples: list[Example], budget_chars: int = MAX_EXAMPLE_CHARS) -> str:
    """Prompt section: the approved code of the most similar past designs."""
    if not examples:
        return ""
    parts = [
        "## Similar past designs",
        "Code that was accepted for visually similar screenshots. Reuse its structure and "
        "conventions where they fit, but build what THIS screenshot shows: its content, sizes "
        "and colors win over the example.",
    ]
    left = budget_chars
    for i, ex in enumerate(examples, 1):
        code = ex.files.get("App.tsx", "")
        if not code or left < 1500:
            break
        if len(code) > left:
            code = code[: left - 40].rsplit("\n", 1)[0] + "\n// … (truncated)"
        left -= len(code)
        parts.append(
            f"\n### Example {i}: {ex.page_type} (similarity {ex.similarity:.2f}, "
            f"score {round(ex.score * 100)}%)\n{ex.summary}\n```tsx\n{code}\n```"
        )
    return "\n".join(parts) if len(parts) > 2 else ""
