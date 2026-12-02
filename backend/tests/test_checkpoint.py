import asyncio
from contextlib import AsyncExitStack

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from app.agent.checkpoint import _postgres_reachable, open_checkpointer
from app.core.config import Settings
from tests.fakes import FakeProvider, FakeRenderer
from tests.test_runs_api import build_app, start_run, wait_for_tasks

UNREACHABLE = "postgresql://d2c:d2c@127.0.0.1:1/d2c"  # nothing listens on port 1
LOCAL = Settings(_env_file=None).database_url
POSTGRES_UP = asyncio.run(_postgres_reachable(LOCAL))


async def test_auto_falls_back_to_memory_without_postgres():
    async with AsyncExitStack() as stack:
        saver, kind = await open_checkpointer(
            Settings(_env_file=None, database_url=UNREACHABLE, checkpointer="auto"), stack
        )
    assert kind == "memory" and isinstance(saver, InMemorySaver)


async def test_memory_is_used_when_configured():
    async with AsyncExitStack() as stack:
        _, kind = await open_checkpointer(Settings(_env_file=None, checkpointer="memory"), stack)
    assert kind == "memory"


@pytest.mark.skipif(not POSTGRES_UP, reason="Postgres is not running (docker compose up -d)")
async def test_postgres_checkpointer_saves_the_run_state(tmp_path):
    """Needs the compose Postgres (`docker compose up -d postgres`); skipped otherwise."""
    settings = Settings(
        _env_file=None,
        llm_provider="anthropic",
        anthropic_api_key="sk-test",
        data_dir=tmp_path,
        checkpointer="postgres",
    )
    async with AsyncExitStack() as stack:
        saver, kind = await open_checkpointer(settings, stack)
        assert kind == "postgres"
        provider = FakeProvider(critiques=[0.95])
        app = build_app(settings, provider, FakeRenderer(scores=[(0.95, 0.99)]))
        app.state.checkpointer = saver
        run_id = (await start_run(app)).json()["run_id"]
        await wait_for_tasks(app)

        checkpoint = await saver.aget_tuple({"configurable": {"thread_id": run_id}})
        assert checkpoint is not None
        values = checkpoint.checkpoint["channel_values"]
        assert values["best"]["iteration"] == 0
        assert values["history"][-1]["next"] == "finalize"
