import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse

from app.api.demo import check_rate
from app.api.deps import (
    ProviderFactory,
    get_bus,
    get_knowledge,
    get_provider_factory,
    get_renderer,
    get_store,
)
from app.core.config import Settings, get_settings
from app.demo.recordings import RecordingStore
from app.images import MAX_UPLOAD_BYTES, ImageValidationError, Viewport, normalize_upload
from app.llm.base import LLMAuthError, LLMError, LLMProvider, LLMRateLimitError
from app.llm.registry import BYOK_MODELS
from app.observability.tracing import trace_url
from app.rag.service import Knowledge
from app.renderer_client import RendererClient
from app.runs.costs import spent_today
from app.runs.events import EventBus
from app.runs.launcher import (
    RunBusyError,
    active_runs,
    build_context,
    is_busy,
    launch,
    load_design_system,
)
from app.runs.models import ACTIVE_STATUSES, RunRecord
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
    trace_url: str | None = None  # Langfuse trace, when tracing is on


def _load_record_or_404(store: RunStore, run_id: str) -> RunRecord:
    try:
        return store.load_record(run_id)
    except RunNotFoundError:
        raise HTTPException(status_code=404, detail="Run not found.") from None


KEY_HEADER = "X-Provider-Key"


def _visitor_provider(
    settings: Settings,
    provider_factory: ProviderFactory,
    key: str,
    provider: str | None,
    model: str | None,
) -> LLMProvider:
    """A provider on the visitor's key (BYOK). The key lives only in the returned object."""
    if not settings.byok_enabled:
        raise HTTPException(status_code=400, detail="This server doesn't accept visitor keys.")
    if len(key) > 300 or not key.isascii() or any(c.isspace() for c in key):
        raise HTTPException(status_code=400, detail="That doesn't look like an API key.")
    name = provider or "anthropic"
    if name not in BYOK_MODELS:
        raise HTTPException(status_code=400, detail=f"Unsupported provider '{name}'.")
    if model is not None and model not in BYOK_MODELS[name]:
        raise HTTPException(status_code=400, detail=f"Unsupported model '{model}' for {name}.")
    return provider_factory(settings, api_key=key, provider=name, model=model)


async def _check_key(provider: LLMProvider) -> None:
    try:
        await provider.check_key()
    except LLMAuthError as e:
        raise HTTPException(status_code=401, detail=str(e)) from None
    except LLMRateLimitError as e:
        raise HTTPException(status_code=429, detail=str(e)) from None
    except LLMError as e:
        raise HTTPException(status_code=502, detail=str(e)) from None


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
    interactive: Annotated[bool, Form()] = False,
    provider_name: Annotated[str | None, Form(alias="provider", max_length=20)] = None,
    model: Annotated[str | None, Form(max_length=60)] = None,
    x_provider_key: Annotated[str | None, Header(alias=KEY_HEADER)] = None,
) -> CreateRunResponse:
    key = (x_provider_key or "").strip() or None
    if key is None:
        if settings.app_mode != "live":
            raise HTTPException(
                status_code=409,
                detail="This demo plays recorded runs. To run live, use your own API key.",
            )
        if not settings.server_key_configured:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"No API key is configured for the '{settings.llm_provider}' provider. "
                    f"Set {settings.llm_provider.upper()}_API_KEY in .env."
                ),
            )
        spent = spent_today(store)
        if spent >= settings.max_daily_cost_usd:
            raise HTTPException(
                status_code=429,
                detail=(
                    f"Today's spend (${spent:.2f}) reached the daily cap "
                    f"(${settings.max_daily_cost_usd:.2f}). Try again tomorrow (UTC)."
                ),
            )
        provider = provider_factory(settings)
    else:
        provider = _visitor_provider(settings, provider_factory, key, provider_name, model)

    if len(active_runs(request.app)) >= settings.max_concurrent_runs:
        raise HTTPException(
            status_code=503, detail="The agent is busy with other runs. Try again in a minute."
        )
    check_rate(request, "runs", settings.runs_per_hour_per_ip)
    if key is not None:
        await _check_key(provider)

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

    run_id = uuid.uuid4().hex
    store.create(
        RunRecord(
            run_id=run_id,
            provider=provider.name,
            model=provider.model,
            viewport=normalized.viewport,
            original_size=normalized.original_size,
            design_system_id=design_system_id,
            interactive=interactive,
            byok=key is not None,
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
            "interactive": interactive,
            "byok": key is not None,
        },
    )
    record = store.load_record(run_id)
    ctx = build_context(request.app, settings, provider, record, design_system=design_system)
    launch(request.app, ctx)

    return CreateRunResponse(run_id=run_id, viewport=normalized.viewport)


@router.get("/runs/{run_id}", response_model=RunSnapshot)
async def get_run(
    run_id: str,
    request: Request,
    store: Annotated[RunStore, Depends(get_store)],
    knowledge: Annotated[Knowledge, Depends(get_knowledge)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> RunSnapshot:
    record = _load_record_or_404(store, run_id)
    if record.replay_of:
        # A replay shows the recording's results once it has played to the end.
        recordings: RecordingStore = request.app.state.recordings
        slug, done = record.replay_of, record.status not in ACTIVE_STATUSES

        def load(name: str):  # noqa: ANN202
            return recordings.load_json(slug, name) if done else None

        return RunSnapshot(
            run=record,
            analysis=load("analysis.json"),
            files=load("files.json"),
            score=load("score.json"),
            assets=[n for n in PUBLIC_ASSETS if done and recordings.asset_path(slug, n)],
            events=len(store.load_events(run_id)),
        )
    return RunSnapshot(
        run=record,
        analysis=store.load_json(run_id, "analysis.json"),
        files=store.load_json(run_id, "files.json"),
        score=store.load_json(run_id, "score.json"),
        assets=[name for name in PUBLIC_ASSETS if store.asset_path(run_id, name)],
        events=len(store.load_events(run_id)),
        saved_as_example=bool(knowledge.examples and await knowledge.examples.has(run_id)),
        trace_url=trace_url(settings, run_id),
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
    run_id: str, name: str, request: Request, store: Annotated[RunStore, Depends(get_store)]
) -> FileResponse:
    record = _load_record_or_404(store, run_id)
    path = store.asset_path(run_id, name)
    if path is None and record.replay_of:
        path = request.app.state.recordings.asset_path(record.replay_of, name)
    if path is None:
        raise HTTPException(status_code=404, detail="Asset not found.")
    return FileResponse(
        path,
        media_type=asset_media_type(name),
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"},
    )


# --- human in the loop (PLAN.md §6.5) -------------------------------------------------------


class AnswerRequest(BaseModel):
    """Answers to the clarify questions, in order. A missing or empty answer uses the default."""

    answers: list[str | None] = Field(default_factory=list, max_length=10)


class Region(BaseModel):
    """Fractions (0–1) of the screenshot."""

    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    width: float = Field(gt=0, le=1)
    height: float = Field(gt=0, le=1)


class RefineRequest(BaseModel):
    region: Region
    feedback: str = Field(min_length=1, max_length=1000)


class ApproveRequest(BaseModel):
    save: bool = True  # save the run as a few-shot example


async def _resume(
    request: Request,
    run_id: str,
    kind: str,
    value: dict,
    summary: dict,
    settings: Settings,
    provider_factory: ProviderFactory,
    key: str | None = None,
) -> dict:
    store: RunStore = request.app.state.store
    record = _load_record_or_404(store, run_id)
    pending = record.pending or {}
    if record.status != "awaiting_user" or pending.get("kind") != kind:
        raise HTTPException(
            status_code=409,
            detail=f"The run is not waiting for {'answers' if kind == 'clarify' else 'a review'}.",
        )
    if is_busy(request.app, run_id):
        raise HTTPException(status_code=409, detail="The run is already continuing.")
    if record.byok:
        # The key isn't kept while the run waits: the visitor sends it again to continue.
        if not key:
            raise HTTPException(status_code=401, detail="Send your API key again to continue.")
        provider = _visitor_provider(settings, provider_factory, key, record.provider, record.model)
    else:
        if not settings.server_key_configured:
            raise HTTPException(status_code=400, detail="No API key is configured to continue.")
        provider = provider_factory(settings)
    ctx = build_context(
        request.app,
        settings,
        provider,
        record,
        design_system=await load_design_system(request.app, record),
    )
    record.status = "running"
    record.pending = None
    store.save_record(record)
    request.app.state.bus.publish(run_id, "resumed", {"kind": kind, **summary})
    try:
        launch(request.app, ctx, mode="resume", resume=value)
    except RunBusyError:
        raise HTTPException(status_code=409, detail="The run is already continuing.") from None
    return {"run_id": run_id, "status": "running"}


@router.post("/runs/{run_id}/answer")
async def answer_questions(
    run_id: str,
    body: AnswerRequest,
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    provider_factory: Annotated[ProviderFactory, Depends(get_provider_factory)],
    x_provider_key: Annotated[str | None, Header(alias=KEY_HEADER)] = None,
) -> dict:
    answers = [(a or "").strip()[:300] for a in body.answers]
    return await _resume(
        request,
        run_id,
        "clarify",
        {"answers": answers},
        {"answers": answers},
        settings,
        provider_factory,
        (x_provider_key or "").strip() or None,
    )


@router.post("/runs/{run_id}/refine")
async def refine_region(
    run_id: str,
    body: RefineRequest,
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    provider_factory: Annotated[ProviderFactory, Depends(get_provider_factory)],
    x_provider_key: Annotated[str | None, Header(alias=KEY_HEADER)] = None,
) -> dict:
    region = body.region.model_dump()
    region["width"] = min(region["width"], 1 - region["x"]) or 0.01
    region["height"] = min(region["height"], 1 - region["y"]) or 0.01
    value = {"action": "refine", "region": region, "feedback": body.feedback.strip()}
    return await _resume(
        request,
        run_id,
        "review",
        value,
        {"action": "refine"},
        settings,
        provider_factory,
        (x_provider_key or "").strip() or None,
    )


@router.post("/runs/{run_id}/approve")
async def approve_run(
    run_id: str,
    body: ApproveRequest,
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    provider_factory: Annotated[ProviderFactory, Depends(get_provider_factory)],
    x_provider_key: Annotated[str | None, Header(alias=KEY_HEADER)] = None,
) -> dict:
    action = "approve" if body.save else "done"
    return await _resume(
        request,
        run_id,
        "review",
        {"action": action},
        {"action": action},
        settings,
        provider_factory,
        (x_provider_key or "").strip() or None,
    )
