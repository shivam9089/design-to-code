import re
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.images import Viewport

RUN_ID_PATTERN = re.compile(r"^[a-f0-9]{32}$")

RunStatus = Literal["running", "awaiting_user", "succeeded", "completed_with_errors", "failed"]
ACTIVE_STATUSES = ("running", "awaiting_user")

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
    "iteration_started",  # {iteration, kind: generate|patch, issues?}
    "patch_applied",  # {iteration, applied[], failed[]}
    "scored",  # {iteration, score, ssim, pixel_score, critique_score, issues, regions, ...}
    "iteration_finished",  # {iteration, decision, score, best_iteration, best_score, next, ...}
    "tokens",  # {palette, mapping, design_system: {id, name} | None, context}
    "retrieved",  # {retrieved: {queries, components, icons, context, chars, ms} | None}
    "finalized",  # {best_iteration, score, iterations, stop_reason}
    "awaiting_user",  # {kind: clarify|review, ...} the run is paused for the user
    "resumed",  # {kind, ...} the user answered; the run continues
    "reviewed",  # {action: approve|done|refine, saved, note}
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
    design_system_id: str | None = None
    interactive: bool = False  # asks clarifying questions and waits for review at the end
    # Benchmark runs: {"eval_id", "sample", "variant"} (app/evals). Empty for normal runs.
    eval: dict[str, str] | None = None
    # Ran on a visitor's own key (BYOK). The key itself is never stored anywhere.
    byok: bool = False
    # Replay of a recorded run (data/recordings/<slug>/): no LLM calls; assets come from there.
    replay_of: str | None = None
    pending: dict[str, Any] | None = None  # what the paused run waits for: {kind, ...}
    active_seconds: float = 0.0  # time spent working, excluding time waiting for the user
    created_at: datetime = Field(default_factory=now)
    finished_at: datetime | None = None
    total_cost_usd: float = 0.0
    score: float | None = None  # combined similarity of the best iteration, 0..1
    best_iteration: int | None = None
    iterations: int = 0
    stop_reason: str | None = None
    error: str | None = None
