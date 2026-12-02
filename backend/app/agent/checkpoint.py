"""LangGraph checkpointer: Postgres when available (pause/resume survives restarts),
otherwise in memory (development without a database)."""

import logging
from contextlib import AsyncExitStack

import psycopg
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver

from app.core.config import Settings

log = logging.getLogger(__name__)


async def _postgres_reachable(url: str) -> bool:
    try:
        conn = await psycopg.AsyncConnection.connect(url, connect_timeout=2)
    except psycopg.Error:
        return False
    await conn.close()
    return True


async def open_checkpointer(
    settings: Settings, stack: AsyncExitStack
) -> tuple[BaseCheckpointSaver, str]:
    """Returns the checkpointer and its kind ("postgres" or "memory"). Connections are
    closed when `stack` closes (app shutdown)."""
    use_postgres = settings.checkpointer == "postgres" or (
        settings.checkpointer == "auto" and await _postgres_reachable(settings.database_url)
    )
    if not use_postgres:
        if settings.checkpointer == "auto":
            log.warning("Postgres is not reachable; LangGraph checkpoints are kept in memory.")
        return InMemorySaver(), "memory"

    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

    saver = await stack.enter_async_context(
        AsyncPostgresSaver.from_conn_string(settings.database_url)
    )
    await saver.setup()  # creates the checkpoint tables if needed (idempotent)
    return saver, "postgres"
