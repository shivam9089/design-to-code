"""Design systems: stored in Postgres (`design_systems`), components and token groups indexed in
the shared chunk table under the library `ds:<id>` (searchable with the same hybrid search)."""

import asyncio
import json
import secrets
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from psycopg import sql
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from app.designsys import components
from app.designsys.tokens import DesignTokens, parse_tokens
from app.rag.embeddings import Embedder
from app.rag.store import ChunkStore

TABLE = "design_systems"


@dataclass
class DesignSystem:
    id: str
    name: str
    tokens: DesignTokens
    files: dict[str, str]  # uploaded component files, by file name
    created_at: datetime

    @property
    def theme_css(self) -> str:
        return self.tokens.theme_css()

    @property
    def mounted_files(self) -> dict[str, str]:
        return components.mounted(self.files)

    @property
    def library(self) -> str:
        return components.library_id(self.id)

    def summary(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "created_at": self.created_at.isoformat(),
            "token_count": self.tokens.count,
            "colors": len(self.tokens.color),
            "components": sorted(
                {n for src in self.files.values() for n in components.exports(src)}
            ),
            "files": sorted(self.files),
        }

    def detail(self) -> dict[str, Any]:
        return {**self.summary(), "tokens": self.tokens.to_json(), "theme_css": self.theme_css}


class DesignSystemService:
    def __init__(
        self,
        pool: AsyncConnectionPool,
        chunks: ChunkStore,
        embedder: Embedder,
        *,
        schema: str = "public",
    ):
        self.pool = pool
        self.chunks = chunks
        self.embedder = embedder
        self._t = sql.Identifier(schema, TABLE)
        self._schema = schema

    async def ensure_schema(self) -> None:
        async with self.pool.connection() as conn:
            await conn.execute(
                sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(self._schema))
            )
            await conn.execute(
                sql.SQL(
                    """CREATE TABLE IF NOT EXISTS {t} (
                        id text PRIMARY KEY,
                        name text NOT NULL,
                        tokens jsonb NOT NULL,
                        files jsonb NOT NULL,
                        created_at timestamptz NOT NULL DEFAULT now()
                    )"""
                ).format(t=self._t)
            )
        await self.chunks.ensure_schema(self.embedder.dim)

    async def create(
        self, tokens_json: bytes | str, files: dict[str, str], *, name: str | None = None
    ) -> DesignSystem:
        """Validates, stores and indexes a design system. Raises TokenError / ComponentError."""
        try:
            data = json.loads(tokens_json)
        except json.JSONDecodeError as e:
            from app.designsys.tokens import TokenError

            raise TokenError(f"tokens.json is not valid JSON: {e.msg} (line {e.lineno}).") from e
        tokens = parse_tokens(data)
        if name:
            tokens.name = name.strip()[:80]
        components.check_files(files)
        ds = DesignSystem(
            id=secrets.token_hex(6),
            name=tokens.name,
            tokens=tokens,
            files=files,
            created_at=datetime.now().astimezone(),
        )
        async with self.pool.connection() as conn:
            await conn.execute(
                sql.SQL(
                    "INSERT INTO {} (id, name, tokens, files, created_at) VALUES (%s,%s,%s,%s,%s)"
                ).format(self._t),
                (ds.id, ds.name, Jsonb(tokens.to_json()), Jsonb(files), ds.created_at),
            )
        await self.index(ds)
        return ds

    async def index(self, ds: DesignSystem) -> int:
        items = components.chunks(ds.id, ds.tokens, ds.files)
        texts = [f"{c.title}\n{c.content}" for c in items]
        embeddings = await asyncio.to_thread(self.embedder.embed_documents, texts)
        await self.chunks.upsert(items, embeddings, self.embedder.name)
        return len(items)

    async def reindex_all(self) -> int:
        """After the chunk table is rebuilt (new embedding model)."""
        total = 0
        for summary in await self.list():
            ds = await self.get(summary["id"])
            if ds:
                total += await self.index(ds)
        return total

    async def list(self) -> list[dict[str, Any]]:
        async with self.pool.connection() as conn:
            cur = await conn.execute(
                sql.SQL(
                    "SELECT id, name, tokens, files, created_at FROM {} ORDER BY created_at DESC"
                ).format(self._t)
            )
            return [_row(r).summary() for r in await cur.fetchall()]

    async def get(self, ds_id: str) -> DesignSystem | None:
        async with self.pool.connection() as conn:
            cur = await conn.execute(
                sql.SQL("SELECT id, name, tokens, files, created_at FROM {} WHERE id = %s").format(
                    self._t
                ),
                (ds_id,),
            )
            row = await cur.fetchone()
        return _row(row) if row else None

    async def delete(self, ds_id: str) -> bool:
        async with self.pool.connection() as conn:
            cur = await conn.execute(
                sql.SQL("DELETE FROM {} WHERE id = %s").format(self._t), (ds_id,)
            )
            deleted = cur.rowcount > 0
        await self.chunks.delete_library(components.library_id(ds_id))
        return deleted


def _row(r: tuple) -> DesignSystem:
    return DesignSystem(
        id=r[0], name=r[1], tokens=DesignTokens.from_json(r[2]), files=dict(r[3]), created_at=r[4]
    )
