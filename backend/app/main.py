import asyncio
import logging
from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.agent.checkpoint import open_checkpointer
from app.api import design_systems, examples, health, runs
from app.core.config import get_settings
from app.llm.registry import get_provider
from app.rag.service import open_knowledge
from app.renderer_client import RendererClient
from app.runs.events import EventBus
from app.runs.launcher import recover_runs
from app.runs.store import RunStore

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    app.state.store = RunStore(settings.data_dir)
    app.state.bus = EventBus(app.state.store)
    app.state.renderer = RendererClient(settings.renderer_url, settings.renderer_timeout_s)
    app.state.tasks = set()
    async with AsyncExitStack() as stack:
        app.state.checkpointer, app.state.checkpointer_kind = await open_checkpointer(
            settings, stack
        )
        app.state.knowledge = await open_knowledge(settings, stack)
        app.state.rag = app.state.knowledge.rag
        # Continue runs a restart interrupted (Postgres checkpoints); paused ones keep waiting.
        await recover_runs(app, settings, get_provider)
        yield
        # Cancel runs still in flight on shutdown (before the checkpointer closes).
        for task in list(app.state.tasks):
            task.cancel()
        if app.state.tasks:
            await asyncio.gather(*app.state.tasks, return_exceptions=True)


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="Design-to-Code Agent API", version=__version__, lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(health.router, prefix="/api", tags=["health"])
    app.include_router(runs.router, prefix="/api", tags=["runs"])
    app.include_router(design_systems.router, prefix="/api", tags=["design systems"])
    app.include_router(examples.router, prefix="/api", tags=["examples"])
    return app


app = create_app()
