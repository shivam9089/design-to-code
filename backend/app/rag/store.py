"""pgvector storage for knowledge-base chunks, with a generated `tsvector` column for keyword
search. One table holds every library (`shadcn`, `lucide`, and `ds:<id>` for each uploaded
design system); `library` is a filter column."""

import re
from dataclasses import dataclass

import psycopg
from pgvector.psycopg import register_vector_async
from psycopg import sql
from psycopg_pool import AsyncConnectionPool

from app.rag.chunking import Chunk

TABLE = "doc_chunks"


class SchemaMismatchError(Exception):
    pass


@dataclass
class Row:
    id: str
    library: str
    component: str
    section: str
    title: str
    content: str
    score: float  # cosine similarity for vector search, ts_rank for text search


async def configure(conn: psycopg.AsyncConnection) -> None:
    await register_vector_async(conn)


def open_pool(database_url: str, *, min_size: int = 1, max_size: int = 4) -> AsyncConnectionPool:
    """A pool whose connections know the `vector` type. Call `await pool.open()` before use."""
    return AsyncConnectionPool(
        database_url, min_size=min_size, max_size=max_size, configure=configure, open=False
    )


def _or_tsquery_terms(text: str) -> str:
    """Keyword query as an OR of words: natural-language queries rarely contain every word of a
    matching chunk, so AND (plainto_tsquery) would miss most of them. ts_rank still rewards
    chunks that match more terms."""
    words = [w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 1]
    return " | ".join(dict.fromkeys(words))


class ChunkStore:
    def __init__(self, pool: AsyncConnectionPool, *, schema: str = "public", table: str = TABLE):
        self.pool = pool
        self._t = sql.Identifier(schema, table)
        self._schema, self._table = schema, table

    async def ensure_schema(self, dim: int) -> None:
        ident = lambda suffix: sql.Identifier(f"{self._table}_{suffix}")  # noqa: E731
        async with self.pool.connection() as conn:
            await conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
            await conn.execute(
                sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(self._schema))
            )
            await conn.execute(
                sql.SQL(
                    """CREATE TABLE IF NOT EXISTS {t} (
                        id text PRIMARY KEY,
                        library text NOT NULL,
                        component text NOT NULL,
                        section text NOT NULL,
                        title text NOT NULL,
                        content text NOT NULL,
                        content_hash text NOT NULL,
                        embed_model text NOT NULL,
                        embedding vector({dim}) NOT NULL,
                        tsv tsvector GENERATED ALWAYS AS (
                            setweight(to_tsvector('english', title), 'A')
                            || setweight(to_tsvector('english', content), 'B')
                        ) STORED,
                        updated_at timestamptz NOT NULL DEFAULT now()
                    )"""
                ).format(t=self._t, dim=sql.Literal(dim))
            )
            await conn.execute(
                sql.SQL(
                    "CREATE INDEX IF NOT EXISTS {i} ON {t} USING hnsw (embedding vector_cosine_ops)"
                ).format(i=ident("embedding_idx"), t=self._t)
            )
            await conn.execute(
                sql.SQL("CREATE INDEX IF NOT EXISTS {i} ON {t} USING gin (tsv)").format(
                    i=ident("tsv_idx"), t=self._t
                )
            )
            await conn.execute(
                sql.SQL("CREATE INDEX IF NOT EXISTS {i} ON {t} (library)").format(
                    i=ident("library_idx"), t=self._t
                )
            )
        current = await self.embedding_dim()
        if current != dim:
            raise SchemaMismatchError(
                f"{self._table}.embedding has {current} dimensions but the embedding model makes "
                f"{dim}. Re-ingest with --rebuild."
            )

    async def drop(self) -> None:
        async with self.pool.connection() as conn:
            await conn.execute(sql.SQL("DROP TABLE IF EXISTS {}").format(self._t))

    async def embedding_dim(self) -> int | None:
        async with self.pool.connection() as conn:
            cur = await conn.execute(
                """SELECT format_type(a.atttypid, a.atttypmod)
                   FROM pg_attribute a
                   JOIN pg_class c ON c.oid = a.attrelid
                   JOIN pg_namespace n ON n.oid = c.relnamespace
                   WHERE n.nspname = %s AND c.relname = %s AND a.attname = 'embedding'""",
                (self._schema, self._table),
            )
            row = await cur.fetchone()
        if not row:
            return None
        m = re.match(r"vector\((\d+)\)", row[0])
        return int(m.group(1)) if m else None

    async def hashes(self) -> dict[str, tuple[str, str]]:
        """id → (content_hash, embed_model) for every stored chunk."""
        async with self.pool.connection() as conn:
            cur = await conn.execute(
                sql.SQL("SELECT id, content_hash, embed_model FROM {}").format(self._t)
            )
            return {r[0]: (r[1], r[2]) for r in await cur.fetchall()}

    async def count(self, library: str | None = None) -> int:
        """Chunks stored (0 when the table does not exist yet)."""
        try:
            async with self.pool.connection() as conn:
                if library:
                    cur = await conn.execute(
                        sql.SQL("SELECT count(*) FROM {} WHERE library = %s").format(self._t),
                        (library,),
                    )
                else:
                    cur = await conn.execute(sql.SQL("SELECT count(*) FROM {}").format(self._t))
                return int((await cur.fetchone())[0])
        except psycopg.errors.UndefinedTable:
            return 0

    async def components(self, library: str) -> list[str]:
        async with self.pool.connection() as conn:
            cur = await conn.execute(
                sql.SQL("SELECT DISTINCT component FROM {} WHERE library = %s ORDER BY 1").format(
                    self._t
                ),
                (library,),
            )
            return [r[0] for r in await cur.fetchall()]

    async def upsert(self, chunks: list[Chunk], embeddings: list[list[float]], model: str) -> None:
        import numpy as np

        async with self.pool.connection() as conn, conn.cursor() as cur:
            await cur.executemany(
                sql.SQL(
                    """INSERT INTO {t} (id, library, component, section, title, content,
                                        content_hash, embed_model, embedding)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                       ON CONFLICT (id) DO UPDATE SET
                         library = EXCLUDED.library, component = EXCLUDED.component,
                         section = EXCLUDED.section, title = EXCLUDED.title,
                         content = EXCLUDED.content, content_hash = EXCLUDED.content_hash,
                         embed_model = EXCLUDED.embed_model, embedding = EXCLUDED.embedding,
                         updated_at = now()"""
                ).format(t=self._t),
                [
                    (
                        c.id,
                        c.library,
                        c.component,
                        c.section,
                        c.title,
                        c.content,
                        c.content_hash,
                        model,
                        np.asarray(e, dtype=np.float32),
                    )
                    for c, e in zip(chunks, embeddings, strict=True)
                ],
            )

    async def delete(self, ids: list[str]) -> None:
        if not ids:
            return
        async with self.pool.connection() as conn:
            await conn.execute(sql.SQL("DELETE FROM {} WHERE id = ANY(%s)").format(self._t), (ids,))

    async def delete_library(self, library: str) -> None:
        async with self.pool.connection() as conn:
            await conn.execute(
                sql.SQL("DELETE FROM {} WHERE library = %s").format(self._t), (library,)
            )

    async def vector_search(
        self, embedding: list[float], *, limit: int, libraries: list[str] | None = None
    ) -> list[Row]:
        import numpy as np

        vec = np.asarray(embedding, dtype=np.float32)
        where = sql.SQL("WHERE library = ANY(%(libs)s)") if libraries else sql.SQL("")
        query = sql.SQL(
            """SELECT id, library, component, section, title, content,
                      1 - (embedding <=> %(vec)s) AS score
               FROM {t} {where}
               ORDER BY embedding <=> %(vec)s
               LIMIT %(limit)s"""
        ).format(t=self._t, where=where)
        async with self.pool.connection() as conn:
            cur = await conn.execute(query, {"vec": vec, "libs": libraries, "limit": limit})
            return [Row(*r) for r in await cur.fetchall()]

    async def text_search(
        self, text: str, *, limit: int, libraries: list[str] | None = None
    ) -> list[Row]:
        terms = _or_tsquery_terms(text)
        if not terms:
            return []
        lib_filter = sql.SQL("AND library = ANY(%(libs)s)") if libraries else sql.SQL("")
        query = sql.SQL(
            """SELECT id, library, component, section, title, content,
                      ts_rank(tsv, q) AS score
               FROM {t}, to_tsquery('english', %(terms)s) q
               WHERE tsv @@ q {lib_filter}
               ORDER BY score DESC, id
               LIMIT %(limit)s"""
        ).format(t=self._t, lib_filter=lib_filter)
        async with self.pool.connection() as conn:
            cur = await conn.execute(query, {"terms": terms, "libs": libraries, "limit": limit})
            return [Row(*r) for r in await cur.fetchall()]

    async def get(self, ids: list[str]) -> dict[str, Row]:
        if not ids:
            return {}
        async with self.pool.connection() as conn:
            cur = await conn.execute(
                sql.SQL(
                    """SELECT id, library, component, section, title, content, 0.0
                       FROM {} WHERE id = ANY(%s)"""
                ).format(self._t),
                (ids,),
            )
            return {r[0]: Row(*r) for r in await cur.fetchall()}
