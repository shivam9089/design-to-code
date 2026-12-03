import asyncio
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sse_starlette.sse import EventSourceResponse

from app.agent.pipeline import LoopLimits, RunContext, run_pipeline
from app.api.deps import (
    ProviderFactory,
    get_bus,
    get_knowledge,
    get_provider_factory,
    get_renderer,
    get_store,
)
from app.core.config import Settings, get_settings
from app.images import MAX_UPLOAD_BYTES, ImageValidationError, Viewport, normalize_upload
from app.rag.service import Knowledge
from app.renderer_client import RendererClient
from app.runs.events import EventBus
from app.runs.models import RunRecord
from app.runs.store import PUBLIC_ASSETS, RunNotFoundError, RunStore, asset_media_type

router = APIRouter()


class CreateRunResponse(BaseModel):
    run_id: str
    viewport: Viewport


class RunSnapshot(BaseModel):
    run: RunRecord
    analysis: dict | None
    files: dict[str, str] | None
    score: dict | None = None
    assets: list[str]
    events: int
    saved_as_example: bool = False


def _load_record_or_404(store: RunStore, run_id: str) -> RunRecord:
    try:
        return store.load_record(run_id)
    except RunNotFoundError:
        raise HTTPException(status_code=404, detail="Run not found.") from None


@router.post("/runs", response_model=CreateRunResponse, status_code=201)
async def create_run(
    request: Request,
    image: Annotated[UploadFile, File(description="UI screenshot (PNG, JPEG or WebP)")],
    settings: Annotated[Settings, Depends(get_settings)],
    store: Annotated[RunStore, Depends(get_store)],
    bus: Annotated[EventBus, Depends(get_bus)],
    renderer: Annotated[RendererClient, Depends(get_renderer)],
    provider_factory: Annotated[ProviderFactory, Depends(get_provider_factory)],
    knowledge: Annotated[Knowledge, Depends(get_knowledge)],
    viewport_width: Annotated[int | None, Form(ge=320, le=1920)] = None,
    design_system_id: Annotated[str | None, Form(pattern=r"^[a-f0-9]{12}$")] = None,
) -> CreateRunResponse:
    if settings.app_mode != "live":
        raise HTTPException(status_code=409, detail="Live runs are disabled (APP_MODE=replay).")
    if not settings.server_key_configured:
        raise HTTPException(
            status_code=400,
            detail=(
                f"No API key is configured for the '{settings.llm_provider}' provider. "
                f"Set {settings.llm_provider.upper()}_API_KEY in .env."
            ),
        )

    design_system = None
    if design_system_id:
        if knowledge.design_systems is None:
            raise HTTPException(status_code=503, detail="Design systems are unavailable.")
        design_system = await knowledge.design_systems.get(design_system_id)
        if design_system is None:
            raise HTTPException(status_code=404, detail="Design system not found.")

    data = await image.read(MAX_UPLOAD_BYTES + 1)
    try:
        normalized = normalize_upload(data, viewport_width)
    except ImageValidationError as e:
        raise HTTPException(status_code=422, detail=str(e)) from None

    provider = provider_factory(settings)
    run_id = uuid.uuid4().hex
    store.create(
        RunRecord(
            run_id=run_id,
            provider=provider.name,
            model=provider.model,
            viewport=normalized.viewport,
            original_size=normalized.original_size,
            design_system_id=design_system_id,
        )
    )
    store.save_bytes(run_id, "original.png", normalized.original_png)
    store.save_bytes(run_id, "reference.png", normalized.reference_png)
    store.save_bytes(run_id, "llm.png", normalized.llm_png)

    # Published before the task starts, so a subscriber always finds the run active.
    bus.publish(
        run_id,
        "run_started",
        {
            "viewport": normalized.viewport.model_dump(),
            "provider": provider.name,
            "model": provider.model,
            "design_system": (
                {"id": design_system.id, "name": design_system.name} if design_system else None
            ),
            "limits": {
                "max_iterations": settings.max_iterations,
                "target_score": settings.target_score,
            },
        },
    )
    ctx = RunContext(
        run_id=run_id,
        provider=provider,
        renderer=renderer,
        store=store,
        bus=bus,
        llm_image=normalized.llm_png,
        viewport=normalized.viewport,
        max_cost_usd=settings.max_run_cost_usd,
        limits=LoopLimits(
            max_iterations=settings.max_iterations,
            target_score=settings.target_score,
            max_seconds=settings.max_run_seconds,
            max_cost_usd=settings.max_run_cost_usd,
        ),
        checkpointer=getattr(request.app.state, "checkpointer", None),
        rag=knowledge.rag,
        design_system=design_system,
        examples=knowledge.examples,
        max_examples=settings.max_examples,
    )
    task = asyncio.create_task(run_pipeline(ctx), name=f"run-{run_id}")
    tasks: set[asyncio.Task] = request.app.state.tasks
    tasks.add(task)
    task.add_done_callback(tasks.discard)

    return CreateRunResponse(run_id=run_id, viewport=normalized.viewport)


@router.get("/runs/{run_id}", response_model=RunSnapshot)
async def get_run(
    run_id: str,
    store: Annotated[RunStore, Depends(get_store)],
    knowledge: Annotated[Knowledge, Depends(get_knowledge)],
) -> RunSnapshot:
    record = _load_record_or_404(store, run_id)
    return RunSnapshot(
        run=record,
        analysis=store.load_json(run_id, "analysis.json"),
        files=store.load_json(run_id, "files.json"),
        score=store.load_json(run_id, "score.json"),
        assets=[name for name in PUBLIC_ASSETS if store.asset_path(run_id, name)],
        events=len(store.load_events(run_id)),
        saved_as_example=bool(knowledge.examples and await knowledge.examples.has(run_id)),
    )


@router.get("/runs/{run_id}/events")
async def stream_events(
    run_id: str,
    store: Annotated[RunStore, Depends(get_store)],
    bus: Annotated[EventBus, Depends(get_bus)],
    last_event_id: Annotated[str | None, Header()] = None,
) -> EventSourceResponse:
    """Server-sent events: full history first, then live events until `run_finished`.
    Reconnecting clients send Last-Event-ID and only receive what they missed."""
    _load_record_or_404(store, run_id)
    after = int(last_event_id) if last_event_id and last_event_id.isdigit() else 0

    async def events():
        async for event in bus.subscribe(run_id, after_seq=after):
            yield {"id": str(event.seq), "data": event.model_dump_json()}

    return EventSourceResponse(events())


@router.get("/runs/{run_id}/assets/{name:path}")
async def get_asset(
    run_id: str, name: str, store: Annotated[RunStore, Depends(get_store)]
) -> FileResponse:
    _load_record_or_404(store, run_id)
    path = store.asset_path(run_id, name)
    if path is None:
        raise HTTPException(status_code=404, detail="Asset not found.")
    return FileResponse(
        path,
        media_type=asset_media_type(name),
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"},
    )
