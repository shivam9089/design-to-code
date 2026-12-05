"""Public demo: what this server offers (live / replay / BYOK), recordings, and replays
(PLAN.md §7.5, §16)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.api.deps import get_bus, get_store
from app.core.config import Settings, get_settings
from app.demo.recordings import Recording, RecordingStore
from app.demo.replay import prune_replays, start_replay
from app.images import Viewport
from app.llm.registry import BYOK_MODELS
from app.runs.events import EventBus
from app.runs.models import RunRecord
from app.runs.store import RunStore, asset_media_type

router = APIRouter()

MAX_ACTIVE_REPLAYS = 50


def get_recordings(request: Request) -> RecordingStore:
    return request.app.state.recordings


def client_ip(request: Request) -> str:
    # Behind a proxy, run uvicorn with --proxy-headers so this is the visitor's address.
    return request.client.host if request.client else "unknown"


def check_rate(request: Request, bucket: str, limit: int) -> None:
    wait = request.app.state.rate_limiter.hit(bucket, client_ip(request), limit)
    if wait is not None:
        minutes = max(1, round(wait / 60))
        raise HTTPException(
            status_code=429,
            detail=f"Too many {bucket} from your address. Try again in about {minutes} min.",
        )


class DemoInfo(BaseModel):
    app_mode: str
    live: bool  # runs on the server's key are available
    byok: bool  # visitors may run with their own key
    byok_models: dict[str, list[str]]  # provider → models (first = default)
    provider: str | None  # the server key's provider/model, when live
    model: str | None
    recordings: int
    max_run_cost_usd: float
    max_iterations: int


@router.get("/demo", response_model=DemoInfo)
async def demo_info(
    settings: Annotated[Settings, Depends(get_settings)],
    recordings: Annotated[RecordingStore, Depends(get_recordings)],
) -> DemoInfo:
    live = settings.app_mode == "live" and settings.server_key_configured
    return DemoInfo(
        app_mode=settings.app_mode,
        live=live,
        byok=settings.byok_enabled,
        byok_models={k: list(v) for k, v in BYOK_MODELS.items()} if settings.byok_enabled else {},
        provider=settings.llm_provider if live else None,
        model=settings.resolved_llm_model if live else None,
        recordings=len(recordings.all()),
        max_run_cost_usd=settings.max_run_cost_usd,
        max_iterations=settings.max_iterations,
    )


@router.get("/recordings", response_model=list[Recording])
async def list_recordings(
    recordings: Annotated[RecordingStore, Depends(get_recordings)],
) -> list[Recording]:
    return recordings.all()


@router.get("/recordings/{slug}/assets/{name:path}")
async def recording_asset(
    slug: str, name: str, recordings: Annotated[RecordingStore, Depends(get_recordings)]
) -> FileResponse:
    path = recordings.asset_path(slug, name)
    if path is None:
        raise HTTPException(status_code=404, detail="Asset not found.")
    return FileResponse(
        path,
        media_type=asset_media_type(name),
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "public, max-age=3600"},
    )


class ReplayRequest(BaseModel):
    speed: float | None = Field(default=None, ge=0.5, le=20)


class ReplayResponse(BaseModel):
    run_id: str
    viewport: Viewport


@router.post("/recordings/{slug}/replay", response_model=ReplayResponse, status_code=201)
async def replay_recording(
    slug: str,
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    store: Annotated[RunStore, Depends(get_store)],
    bus: Annotated[EventBus, Depends(get_bus)],
    recordings: Annotated[RecordingStore, Depends(get_recordings)],
    body: ReplayRequest | None = None,
) -> ReplayResponse:
    recording = recordings.get(slug)
    if recording is None:
        raise HTTPException(status_code=404, detail="Recording not found.")
    check_rate(request, "replays", settings.replays_per_hour_per_ip)
    active = sum(1 for t in request.app.state.tasks if t.get_name().startswith("replay-"))
    if active >= MAX_ACTIVE_REPLAYS:
        raise HTTPException(status_code=503, detail="Too many replays right now. Try again soon.")
    prune_replays(store, settings.replay_retention_hours)

    speed = (body.speed if body and body.speed else None) or settings.replay_speed
    events = recordings.events(slug)
    run_id = uuid.uuid4().hex
    store.create(
        RunRecord(
            run_id=run_id,
            provider=recording.provider,
            model=recording.model,
            viewport=recording.viewport,
            original_size=recording.original_size,
            replay_of=slug,
        )
    )
    bus.publish(
        run_id,
        "run_started",
        {
            **events[0].data,
            "replay": {
                "slug": slug,
                "title": recording.title,
                "speed": speed,
                "recorded_at": recording.recorded_at.isoformat(),
            },
        },
    )
    start_replay(request.app, run_id, recording, speed, settings.replay_max_gap_s)
    return ReplayResponse(run_id=run_id, viewport=recording.viewport)
