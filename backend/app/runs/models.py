import re
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.images import Viewport

RUN_ID_PATTERN = re.compile(r"^[a-f0-9]{32}$")

RunStatus = Literal["running", "succeeded", "completed_with_errors", "failed"]

# Event types streamed to the UI (and saved to events.jsonl, which Phase 8 replays).
EventType = Literal[
    "run_started",  # {viewport, provider, model}
    "step_started",  # {step, label}
    "step_finished",  # {step, duration_ms, summary}
    "llm_call",  # LLMCall
    "analysis",  # {analysis}
    "code_delta",  # {text}
    "file_updated",  # {path, content}
    "render_done",  # {ok, build_errors, console_errors, timings}
    "scored",  # {score, pixel_score, ssim, regions, size_mismatch, weights}
    "error",  # {step, kind, message}
    "run_finished",  # {status, total_cost_usd, duration_ms}
]
TERMINAL_EVENT: EventType = "run_finished"


def now() -> datetime:
    return datetime.now(UTC)


class RunEvent(BaseModel):
    seq: int
    type: EventType
    ts: datetime = Field(default_factory=now)
    data: dict[str, Any] = Field(default_factory=dict)


class RunRecord(BaseModel):
    run_id: str
    status: RunStatus = "running"
    provider: str
    model: str
    viewport: Viewport
    original_size: tuple[int, int]
    created_at: datetime = Field(default_factory=now)
    finished_at: datetime | None = None
    total_cost_usd: float = 0.0
    score: float | None = None  # combined similarity of the final render, 0..1
    error: str | None = None
