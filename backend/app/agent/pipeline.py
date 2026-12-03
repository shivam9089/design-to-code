"""Runs the agent graph for one run and records the outcome.

The graph (app/agent/graph.py) does the work and streams progress through the event bus.
This module wraps it: thread id = run id (so a checkpointer can resume it), error handling,
and the run record. If the run fails after at least one version was scored, the best version
is still kept.

An interactive run pauses at a LangGraph interrupt (clarify, review): the record becomes
`awaiting_user` with what it waits for in `pending`, and an `awaiting_user` event goes out.
`mode="resume"` continues it with the user's answer; `mode="continue"` picks up a run that a
server restart cut off, from its last checkpoint.
"""

import logging
import time
from typing import Any, Literal

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from app.agent.code import CodeExtractionError
from app.agent.context import BudgetExceededError, LoopLimits, RunContext
from app.agent.graph import RENDER_ASSETS, build_graph
from app.llm.base import LLMError
from app.renderer_client import RendererError
from app.runs.models import RunStatus, now
from app.runs.store import iteration_path

__all__ = ["LoopLimits", "RunContext", "run_pipeline"]

log = logging.getLogger(__name__)
RECURSION_LIMIT = 100


def _keep_best(ctx: RunContext, best: dict) -> None:
    ctx.store.save_files(ctx.run_id, best["files"])
    for name in RENDER_ASSETS:
        data = ctx.store.load_bytes(ctx.run_id, iteration_path(best["iteration"], name))
        if data is not None:
            ctx.store.save_bytes(ctx.run_id, name, data)
    for path, content in best["files"].items():
        ctx.emit("file_updated", {"path": path, "content": content, "iteration": best["iteration"]})


def _pause(ctx: RunContext, payload: dict[str, Any], final: dict, session_s: float) -> RunStatus:
    best = final.get("best")
    record = ctx.store.load_record(ctx.run_id)
    record.status = "awaiting_user"
    record.pending = payload
    record.active_seconds = round(record.active_seconds + session_s, 3)
    record.total_cost_usd = round(ctx.total_cost_usd, 6)
    record.score = best["score"] if best else None
    record.best_iteration = best["iteration"] if best else None
    record.iterations = len(final.get("history", []))
    record.stop_reason = final.get("stop_reason")
    ctx.store.save_record(record)
    ctx.emit("awaiting_user", payload)
    return "awaiting_user"


async def run_pipeline(
    ctx: RunContext,
    *,
    mode: Literal["start", "resume", "continue"] = "start",
    resume: Any = None,
) -> RunStatus:
    started = time.perf_counter()
    if ctx.checkpointer is None:
        ctx.checkpointer = InMemorySaver()  # needed to read the last state after a failure
    graph = build_graph(ctx)
    config = {"configurable": {"thread_id": ctx.run_id}, "recursion_limit": RECURSION_LIMIT}
    status: RunStatus = "failed"
    error_message: str | None = None
    final: dict = {}

    graph_input: Any = {}
    if mode == "resume":
        graph_input = Command(resume=resume)
    elif mode == "continue":
        snapshot = await graph.aget_state(config)
        # From the last checkpoint; a run cut off before its first checkpoint starts over.
        graph_input = None if snapshot.values or snapshot.next else {}

    try:
        final = await graph.ainvoke(graph_input, config)
        snapshot = await graph.aget_state(config)
        if snapshot.interrupts:
            return _pause(
                ctx, dict(snapshot.interrupts[0].value), final, time.perf_counter() - started
            )
        best = final.get("best")
        if best is None:
            status = "failed"
            error_message = final.get("stop_reason") or "No version rendered."
        elif not best.get("render_ok", True):
            status = "completed_with_errors"  # the best version still has runtime errors
        else:
            status = "succeeded"
    except Exception as e:
        if isinstance(e, LLMError):
            if e.call is not None:
                ctx.calls.append(e.call)
                ctx.total_cost_usd += e.call.cost_usd or 0.0
                ctx.store.append_jsonl(ctx.run_id, "llm_calls.jsonl", e.call.model_dump_json())
            kind = e.kind
            error_message = str(e)
        elif isinstance(e, RendererError | CodeExtractionError | BudgetExceededError):
            kind = type(e).__name__
            error_message = str(e)
        else:
            log.exception("Run %s failed in step %s", ctx.run_id, ctx.current_step)
            kind = "internal"
            error_message = "Unexpected server error. See the backend logs."
        ctx.emit("error", {"step": ctx.current_step, "kind": kind, "message": error_message})

        # Keep the best version scored before the failure, if any.
        final = dict((await graph.aget_state(config)).values)
        if best := final.get("best"):
            _keep_best(ctx, best)
            status = "completed_with_errors"

    best = final.get("best")
    record = ctx.store.load_record(ctx.run_id)
    record.status = status
    record.pending = None
    record.active_seconds = round(record.active_seconds + time.perf_counter() - started, 3)
    record.finished_at = now()
    record.total_cost_usd = round(ctx.total_cost_usd, 6)
    record.score = best["score"] if best else None
    record.best_iteration = best["iteration"] if best else None
    record.iterations = len(final.get("history", []))
    record.stop_reason = final.get("stop_reason")
    record.error = error_message
    ctx.store.save_record(record)

    ctx.emit(
        "run_finished",
        {
            "status": status,
            "total_cost_usd": record.total_cost_usd,
            "score": record.score,
            "best_iteration": record.best_iteration,
            "stop_reason": record.stop_reason,
            "duration_ms": int(record.active_seconds * 1000),
        },
    )
    return status
