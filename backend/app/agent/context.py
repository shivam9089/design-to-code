"""Per-run dependencies and helpers shared by the graph nodes.

Nothing here is checkpointed: the LangGraph state holds only plain data (code, scores,
issues), and this context is rebuilt when a run starts or resumes.
"""

import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver

from app.designsys.service import DesignSystem
from app.images import Viewport
from app.llm.base import LLMCall, LLMProvider
from app.observability.tracing import RunTracer
from app.rag.examples import ExampleStore
from app.rag.retrieval import RagService
from app.renderer_client import RendererClient
from app.runs.events import EventBus
from app.runs.store import RunStore

CODE_DELTA_FLUSH_CHARS = 400
CODE_DELTA_FLUSH_SECONDS = 0.15


class BudgetExceededError(Exception):
    pass


@dataclass
class LoopLimits:
    max_iterations: int = 4
    target_score: float = 0.90
    max_seconds: float = 900
    max_cost_usd: float = 1.50
    max_repairs: int = 2  # repair attempts per iteration after a build or runtime error


@dataclass
class RunContext:
    run_id: str
    provider: LLMProvider
    renderer: RendererClient
    store: RunStore
    bus: EventBus
    llm_image: bytes
    viewport: Viewport
    max_cost_usd: float
    limits: LoopLimits = field(default_factory=LoopLimits)
    checkpointer: BaseCheckpointSaver | None = None
    rag: RagService | None = None  # None: no knowledge base, generate with plain Tailwind
    design_system: DesignSystem | None = None  # tokens → theme CSS, components → ./ds/*
    examples: ExampleStore | None = None  # saved runs used as few-shot examples
    max_examples: int = 2
    interactive: bool = False  # clarify questions + review at the end (LangGraph interrupts)
    # Ablations (app/evals): prompt versions / effort per step that override the defaults, and
    # a cap that keeps a saved run of the same screenshot out of the few-shot examples.
    prompt_versions: dict[str, int] = field(default_factory=dict)
    effort: dict[str, str] = field(default_factory=dict)
    max_example_image_similarity: float | None = None
    tracer: RunTracer = field(default_factory=RunTracer)  # Langfuse, or a no-op
    total_cost_usd: float = 0.0
    calls: list[LLMCall] = field(default_factory=list)
    current_step: str = "analyze"
    started: float = field(default_factory=time.monotonic)

    def emit(self, type, data=None):  # noqa: ANN001 - thin wrapper over EventBus.publish
        return self.bus.publish(self.run_id, type, data)

    @property
    def elapsed_s(self) -> float:
        return time.monotonic() - self.started

    def record_call(self, call: LLMCall) -> None:
        self.calls.append(call)
        self.total_cost_usd += call.cost_usd or 0.0
        self.store.append_jsonl(self.run_id, "llm_calls.jsonl", call.model_dump_json())
        self.emit("llm_call", call.model_dump())
        if self.total_cost_usd > self.max_cost_usd:
            raise BudgetExceededError(
                f"Run cost ${self.total_cost_usd:.3f} exceeded the ${self.max_cost_usd:.2f} cap."
            )

    @asynccontextmanager
    async def step(
        self, name: str, label: str, iteration: int | None = None
    ) -> AsyncIterator[dict[str, Any]]:
        """Emits step_started / step_finished around a block. Set `info["summary"]` inside it.
        If the block raises, only step_started is sent; the run's error event names the step."""
        self.current_step = name
        self.emit("step_started", {"step": name, "label": label, "iteration": iteration})
        self.tracer.step_started(name, label, iteration)
        t0 = time.perf_counter()
        info: dict[str, Any] = {"summary": ""}
        try:
            yield info
        except BaseException as e:
            ms = int((time.perf_counter() - t0) * 1000)
            self.tracer.step_finished(name, "", ms, error=f"{type(e).__name__}: {e}")
            raise
        duration_ms = int((time.perf_counter() - t0) * 1000)
        self.tracer.step_finished(name, info["summary"], duration_ms)
        self.emit(
            "step_finished",
            {
                "step": name,
                "iteration": iteration,
                "duration_ms": duration_ms,
                "summary": info["summary"],
            },
        )


class DeltaBuffer:
    """Coalesces streamed tokens into fewer, larger `code_delta` events."""

    def __init__(self, ctx: RunContext):
        self._ctx = ctx
        self._parts: list[str] = []
        self._size = 0
        self._last_flush = time.monotonic()

    async def add(self, text: str) -> None:
        self._parts.append(text)
        self._size += len(text)
        if (
            self._size >= CODE_DELTA_FLUSH_CHARS
            or time.monotonic() - self._last_flush >= CODE_DELTA_FLUSH_SECONDS
        ):
            self.flush()

    def flush(self) -> None:
        if self._parts:
            self._ctx.emit("code_delta", {"text": "".join(self._parts)})
            self._parts, self._size = [], 0
        self._last_flush = time.monotonic()
