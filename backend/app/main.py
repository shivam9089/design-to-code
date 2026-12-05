import asyncio
import logging
from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.agent.checkpoint import open_checkpointer
from app.api import demo, design_systems, evals, examples, export, health, runs
from app.core import redact
from app.core.config import get_settings
from app.core.ratelimit import RateLimiter
from app.demo.recordings import RecordingStore
from app.demo.replay import prune_replays
from app.llm.registry import get_provider
from app.rag.service import open_knowledge
from app.renderer_client import RendererClient
from app.runs.events import EventBus
from app.runs.launcher import recover_runs
from app.runs.store import RunStore

log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    redact.install()  # after uvicorn set up its handlers: no API key reaches a log line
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
        if removed := prune_replays(app.state.store, settings.replay_retention_hours):
            log.info("Removed %d old replay runs", removed)
        yield
        # Cancel runs still in flight on shutdown (before the checkpointer closes).
        for task in list(app.state.tasks):
            task.cancel()
        if app.state.tasks:
            await asyncio.gather(*app.state.tasks, return_exceptions=True)


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="Design-to-Code Agent API", version=__version__, lifespan=lifespan)
    app.state.recordings = RecordingStore(settings.recordings_dir)
    app.state.rate_limiter = RateLimiter()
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
    app.include_router(evals.router, prefix="/api", tags=["evals"])
    app.include_router(demo.router, prefix="/api", tags=["demo"])
    app.include_router(export.router, prefix="/api", tags=["export"])
    return app


app = create_app()
