import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api import health, runs
from app.core.config import get_settings
from app.renderer_client import RendererClient
from app.runs.events import EventBus
from app.runs.store import RunStore

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    app.state.store = RunStore(settings.data_dir)
    app.state.bus = EventBus(app.state.store)
    app.state.renderer = RendererClient(settings.renderer_url, settings.renderer_timeout_s)
    app.state.tasks = set()
    yield
    # Cancel runs still in flight on shutdown.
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
    return app


app = create_app()
