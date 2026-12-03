import asyncio
import time
from typing import Annotated, Literal

import httpx
import psycopg
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from app import __version__
from app.core.config import Settings, get_settings

router = APIRouter()

CHECK_TIMEOUT_S = 1.5


class DependencyCheck(BaseModel):
    status: Literal["ok", "unavailable"]
    latency_ms: int | None = None
    detail: str | None = None


class ConfigSummary(BaseModel):
    llm_provider: str
    llm_model: str
    app_mode: str
    byok_enabled: bool
    server_key_configured: bool  # never the key itself
    checkpointer: str  # "postgres", "memory" or "not started"
    rag: str  # "on (N chunks)", "off", "off: <reason>" or "not started"
    design_systems: str  # "on (N)", "off", "off: no database"
    examples: str  # "on (N saved)", "off", "off: no database"
    max_iterations: int
    target_score: float


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    checks: dict[str, DependencyCheck]
    config: ConfigSummary


async def check_database(url: str) -> DependencyCheck:
    start = time.perf_counter()
    try:
        async with await psycopg.AsyncConnection.connect(
            url, connect_timeout=CHECK_TIMEOUT_S
        ) as conn:
            await conn.execute("SELECT 1")
    except Exception as exc:  # any failure means "unavailable" for a health probe
        return DependencyCheck(status="unavailable", detail=type(exc).__name__)
    return DependencyCheck(status="ok", latency_ms=int((time.perf_counter() - start) * 1000))


async def check_renderer(base_url: str) -> DependencyCheck:
    start = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=CHECK_TIMEOUT_S) as client:
            resp = await client.get(f"{base_url.rstrip('/')}/health")
            resp.raise_for_status()
    except Exception as exc:
        return DependencyCheck(status="unavailable", detail=type(exc).__name__)
    return DependencyCheck(status="ok", latency_ms=int((time.perf_counter() - start) * 1000))


@router.get("/health", response_model=HealthResponse)
async def health(
    request: Request, settings: Annotated[Settings, Depends(get_settings)]
) -> HealthResponse:
    database, renderer = await asyncio.gather(
        check_database(settings.database_url), check_renderer(settings.renderer_url)
    )
    checks = {"database": database, "renderer": renderer}
    knowledge = getattr(request.app.state, "knowledge", None)
    status = knowledge.status if knowledge else {}
    overall = "ok" if all(c.status == "ok" for c in checks.values()) else "degraded"
    return HealthResponse(
        status=overall,
        version=__version__,
        checks=checks,
        config=ConfigSummary(
            llm_provider=settings.llm_provider,
            llm_model=settings.resolved_llm_model,
            app_mode=settings.app_mode,
            byok_enabled=settings.byok_enabled,
            server_key_configured=settings.server_key_configured,
            checkpointer=getattr(request.app.state, "checkpointer_kind", "not started"),
            rag=status.get("rag", "not started"),
            design_systems=status.get("design_systems", "not started"),
            examples=status.get("examples", "not started"),
            max_iterations=settings.max_iterations,
            target_score=settings.target_score,
        ),
    )
