"""Starting, resuming and recovering runs.

A run's LangGraph state lives in the checkpointer; everything else it needs (provider, renderer,
design system, limits) is rebuilt here from the run record and the settings. The same code
starts a new run, resumes one the user answered, and continues runs that a server restart
interrupted (PLAN.md §6.5).
"""

import asyncio
import logging
import time
from typing import Any, Literal

from fastapi import FastAPI

from app.agent.context import LoopLimits, RunContext
from app.agent.pipeline import run_pipeline
from app.core.config import Settings
from app.designsys.service import DesignSystem
from app.llm.base import LLMProvider
from app.observability.tracing import tracer_for_run
from app.rag.service import Knowledge
from app.runs.models import RunRecord, now
from app.runs.store import RunStore

log = logging.getLogger(__name__)


class RunBusyError(Exception):
    """The run is already being worked on in this process."""


def build_context(
    app: FastAPI,
    settings: Settings,
    provider: LLMProvider,
    record: RunRecord,
    *,
    design_system: DesignSystem | None,
) -> RunContext:
    store: RunStore = app.state.store
    knowledge: Knowledge = getattr(app.state, "knowledge", None) or Knowledge()
    llm_image = store.load_bytes(record.run_id, "llm.png")
    if llm_image is None:
        raise RuntimeError(f"Run {record.run_id} has no uploaded image.")
    if getattr(app.state, "checkpointer", None) is None:
        # Tests and setups without a lifespan: one shared in-memory saver, so runs can resume.
        from langgraph.checkpoint.memory import InMemorySaver

        app.state.checkpointer = InMemorySaver()
    ctx = RunContext(
        run_id=record.run_id,
        provider=provider,
        renderer=app.state.renderer,
        store=store,
        bus=app.state.bus,
        llm_image=llm_image,
        viewport=record.viewport,
        max_cost_usd=settings.max_run_cost_usd,
        limits=LoopLimits(
            max_iterations=settings.max_iterations,
            target_score=settings.target_score,
            max_seconds=settings.max_run_seconds,
            max_cost_usd=settings.max_run_cost_usd,
        ),
        checkpointer=app.state.checkpointer,
        rag=knowledge.rag,
        design_system=design_system,
        # Visitor runs (BYOK) neither use nor become few-shot examples: their screenshots stay
        # out of other runs' prompts and out of the examples table.
        examples=None if record.byok else knowledge.examples,
        max_examples=settings.max_examples,
        interactive=record.interactive,
        tracer=tracer_for_run(settings, record.run_id, byok=record.byok),
    )
    # Budgets count work done before a pause too, but not the time spent waiting for the user.
    ctx.total_cost_usd = record.total_cost_usd
    ctx.started = time.monotonic() - record.active_seconds
    return ctx


async def load_design_system(app: FastAPI, record: RunRecord) -> DesignSystem | None:
    knowledge: Knowledge = getattr(app.state, "knowledge", None) or Knowledge()
    if not record.design_system_id or knowledge.design_systems is None:
        return None
    return await knowledge.design_systems.get(record.design_system_id)


def launch(
    app: FastAPI,
    ctx: RunContext,
    *,
    mode: Literal["start", "resume", "continue"] = "start",
    resume: Any = None,
) -> asyncio.Task:
    """Runs the pipeline in the background. One task per run at a time."""
    active = active_runs(app)
    if ctx.run_id in active:
        raise RunBusyError(ctx.run_id)
    active.add(ctx.run_id)
    task = asyncio.create_task(
        run_pipeline(ctx, mode=mode, resume=resume), name=f"run-{ctx.run_id}"
    )
    tasks: set[asyncio.Task] = app.state.tasks
    tasks.add(task)

    def done(t: asyncio.Task) -> None:
        tasks.discard(t)
        active.discard(ctx.run_id)

    task.add_done_callback(done)
    return task


def active_runs(app: FastAPI) -> set[str]:
    """Ids of runs whose pipeline task is running in this process."""
    return app.state.__dict__.setdefault("active_runs", set())


def is_busy(app: FastAPI, run_id: str) -> bool:
    return run_id in active_runs(app)


def _fail(app: FastAPI, record: RunRecord, message: str) -> None:
    record.status = "completed_with_errors" if record.score is not None else "failed"
    record.error = message
    record.pending = None
    record.finished_at = now()
    app.state.store.save_record(record)
    app.state.bus.publish(
        record.run_id, "error", {"step": "restart", "kind": "restart", "message": message}
    )
    app.state.bus.publish(
        record.run_id,
        "run_finished",
        {
            "status": record.status,
            "total_cost_usd": record.total_cost_usd,
            "score": record.score,
            "best_iteration": record.best_iteration,
            "stop_reason": record.stop_reason,
            "duration_ms": int(record.active_seconds * 1000),
        },
    )


async def recover_runs(app: FastAPI, settings: Settings, provider_factory) -> dict[str, int]:  # noqa: ANN001
    """After a restart: continue runs that were working (Postgres checkpoints), keep paused
    ones waiting, and close the ones that cannot resume (in-memory checkpoints are gone)."""
    store: RunStore = app.state.store
    durable = getattr(app.state, "checkpointer_kind", "memory") == "postgres"
    counts = {"continued": 0, "waiting": 0, "closed": 0, "skipped": 0}
    for record in store.list_records():
        if record.status not in ("running", "awaiting_user"):
            continue
        if record.eval:
            # Benchmark runs belong to the eval CLI process, which may still be running them;
            # an interrupted eval closes its own runs when it is resumed.
            counts["skipped"] += 1
            continue
        if record.replay_of:
            _fail(app, record, "The server restarted during the replay. Start it again.")
            counts["closed"] += 1
            continue
        if record.byok and record.status == "running":
            # Visitor keys are never stored, so nothing can continue this run.
            _fail(app, record, "The server restarted, and your key isn't stored. Start again.")
            counts["closed"] += 1
            continue
        if not durable:
            _fail(app, record, "The server restarted and this run's checkpoints were in memory.")
            counts["closed"] += 1
            continue
        if record.status == "awaiting_user":
            counts["waiting"] += 1  # BYOK runs resume with the key sent again
            continue
        if not settings.server_key_configured:
            _fail(app, record, "The server restarted without an API key to continue this run.")
            counts["closed"] += 1
            continue
        try:
            ctx = build_context(
                app,
                settings,
                provider_factory(settings),
                record,
                design_system=await load_design_system(app, record),
            )
        except Exception as e:  # a broken run folder must not stop the server from starting
            log.warning("Cannot continue run %s: %s", record.run_id, e)
            _fail(app, record, f"The server restarted and the run could not continue: {e}")
            counts["closed"] += 1
            continue
        app.state.bus.publish(record.run_id, "resumed", {"kind": "restart"})
        launch(app, ctx, mode="continue")
        counts["continued"] += 1
    if any(counts.values()):
        log.info("Recovered runs after restart: %s", counts)
    return counts
