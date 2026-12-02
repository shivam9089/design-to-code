"""Single-pass pipeline: analyze → generate → render → evaluate (no loop yet).

Phase 3 turns these steps into LangGraph nodes and adds evaluate → critique → patch.
Every step reports progress through the event bus, which the UI streams over SSE.
"""

import base64
import logging
import time
from dataclasses import dataclass, field

from app.agent import prompts
from app.agent.code import CodeExtractionError, extract_code
from app.agent.schemas import LayoutAnalysis
from app.agent.scoring import Score, combined_score
from app.images import Viewport
from app.llm.base import Effort, LLMCall, LLMError, LLMImage, LLMProvider
from app.renderer_client import RendererClient, RendererError, RenderResult
from app.runs.events import EventBus
from app.runs.models import RunStatus, now
from app.runs.store import RunStore

log = logging.getLogger(__name__)

EFFORT: dict[str, Effort] = {"analyze": "high", "generate": "high"}
CODE_DELTA_FLUSH_CHARS = 400
CODE_DELTA_FLUSH_SECONDS = 0.15


class BudgetExceededError(Exception):
    pass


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
    total_cost_usd: float = 0.0
    calls: list[LLMCall] = field(default_factory=list)

    def emit(self, type, data=None):  # noqa: ANN001 - thin wrapper over EventBus.publish
        return self.bus.publish(self.run_id, type, data)

    def record_call(self, call: LLMCall) -> None:
        self.calls.append(call)
        self.total_cost_usd += call.cost_usd or 0.0
        self.store.append_jsonl(self.run_id, "llm_calls.jsonl", call.model_dump_json())
        self.emit("llm_call", call.model_dump())
        if self.total_cost_usd > self.max_cost_usd:
            raise BudgetExceededError(
                f"Run cost ${self.total_cost_usd:.3f} exceeded the ${self.max_cost_usd:.2f} cap."
            )


class _DeltaBuffer:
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


async def _analyze(ctx: RunContext, image: LLMImage) -> LayoutAnalysis:
    analysis, call = await ctx.provider.generate_structured(
        step="analyze",
        system=prompts.system_prompt(),
        prompt=prompts.render("analyze", width=ctx.viewport.width, height=ctx.viewport.height),
        schema=LayoutAnalysis,
        images=[image],
        effort=EFFORT["analyze"],
    )
    ctx.record_call(call)
    ctx.store.save_json(ctx.run_id, "analysis.json", analysis.model_dump())
    ctx.emit("analysis", {"analysis": analysis.model_dump()})
    return analysis


async def _generate(ctx: RunContext, image: LLMImage, analysis: LayoutAnalysis) -> dict[str, str]:
    buffer = _DeltaBuffer(ctx)
    text, call = await ctx.provider.stream_text(
        step="generate",
        system=prompts.system_prompt(),
        prompt=prompts.render(
            "generate",
            width=ctx.viewport.width,
            height=ctx.viewport.height,
            analysis_json=analysis.model_dump_json(indent=2),
        ),
        images=[image],
        effort=EFFORT["generate"],
        on_text=buffer.add,
    )
    buffer.flush()
    ctx.record_call(call)
    files = {"App.tsx": extract_code(text)}
    ctx.store.save_files(ctx.run_id, files)
    for path, content in files.items():
        ctx.emit("file_updated", {"path": path, "content": content})
    return files


async def _render(ctx: RunContext, files: dict[str, str]) -> RenderResult:
    result = await ctx.renderer.render(files, ctx.viewport)
    if result.screenshot_png_b64:
        ctx.store.save_bytes(ctx.run_id, "render.png", base64.b64decode(result.screenshot_png_b64))
    if result.html:
        ctx.store.save_bytes(ctx.run_id, "render.html", result.html.encode("utf-8"))
    ctx.emit(
        "render_done",
        {
            "ok": result.ok,
            "has_screenshot": result.screenshot_png_b64 is not None,
            "build_errors": [e.model_dump() for e in result.build_errors],
            "console_errors": result.console_errors,
            "timings": result.timings,
        },
    )
    return result


async def _evaluate(ctx: RunContext, render_png: bytes) -> Score:
    """Diffs the render against the reference image (the original at viewport size)."""
    reference = ctx.store.load_bytes(ctx.run_id, "reference.png")
    if reference is None:
        raise RendererError("The reference image for this run is missing.")
    diff = await ctx.renderer.diff(reference, render_png)
    ctx.store.save_bytes(ctx.run_id, "diff.png", base64.b64decode(diff.heatmap_png_b64))
    score = combined_score(ssim=diff.ssim, pixel_score=diff.pixel_score)
    details = {
        **score.model_dump(),
        "regions": [r.model_dump() for r in diff.regions],
        "size_mismatch": diff.size_mismatch,
        "timings": diff.timings,
    }
    ctx.store.save_json(ctx.run_id, "score.json", details)
    ctx.emit("scored", details)
    return score


async def run_pipeline(ctx: RunContext) -> RunStatus:
    started = time.perf_counter()
    image = LLMImage(media_type="image/png", data=ctx.llm_image)
    status: RunStatus = "failed"
    final_score: float | None = None
    error_message: str | None = None
    step = "analyze"

    async def timed(step_name: str, label: str, coro, summary):  # noqa: ANN001
        nonlocal step
        step = step_name
        ctx.emit("step_started", {"step": step_name, "label": label})
        t0 = time.perf_counter()
        result = await coro
        ctx.emit(
            "step_finished",
            {
                "step": step_name,
                "duration_ms": int((time.perf_counter() - t0) * 1000),
                "summary": summary(result),
            },
        )
        return result

    try:
        analysis = await timed(
            "analyze",
            "Analyzing the screenshot",
            _analyze(ctx, image),
            lambda a: f"{len(a.sections)} sections, {len(a.colors)} colors · {a.page_type}",
        )
        files = await timed(
            "generate",
            "Generating React + Tailwind code",
            _generate(ctx, image, analysis),
            lambda f: f"{sum(c.count(chr(10)) for c in f.values())} lines in {len(f)} file(s)",
        )
        rendered = await timed(
            "render",
            "Rendering in the sandbox",
            _render(ctx, files),
            lambda r: "rendered" if r.ok else "rendered with errors",
        )
        status = "succeeded" if rendered.ok else "completed_with_errors"
        if rendered.screenshot_png_b64:
            try:
                score = await timed(
                    "evaluate",
                    "Comparing with the original",
                    _evaluate(ctx, base64.b64decode(rendered.screenshot_png_b64)),
                    lambda s: (
                        f"score {s.score:.0%} · SSIM {s.ssim:.2f} · pixels {s.pixel_score:.0%}"
                    ),
                )
                final_score = score.score
            except RendererError as e:
                # The code was generated and rendered; only the comparison failed.
                status = "completed_with_errors"
                error_message = str(e)
                ctx.emit("error", {"step": step, "kind": "RendererError", "message": str(e)})
    except LLMError as e:
        if e.call is not None:
            ctx.calls.append(e.call)
            ctx.total_cost_usd += e.call.cost_usd or 0.0
            ctx.store.append_jsonl(ctx.run_id, "llm_calls.jsonl", e.call.model_dump_json())
        error_message = str(e)
        ctx.emit("error", {"step": step, "kind": e.kind, "message": error_message})
    except (RendererError, CodeExtractionError, BudgetExceededError) as e:
        error_message = str(e)
        ctx.emit("error", {"step": step, "kind": type(e).__name__, "message": error_message})
    except Exception:
        log.exception("Run %s failed in step %s", ctx.run_id, step)
        error_message = "Unexpected server error. See the backend logs."
        ctx.emit("error", {"step": step, "kind": "internal", "message": error_message})

    record = ctx.store.load_record(ctx.run_id)
    record.status = status
    record.finished_at = now()
    record.total_cost_usd = round(ctx.total_cost_usd, 6)
    record.score = final_score
    record.error = error_message
    ctx.store.save_record(record)

    ctx.emit(
        "run_finished",
        {
            "status": status,
            "total_cost_usd": record.total_cost_usd,
            "score": final_score,
            "duration_ms": int((time.perf_counter() - started) * 1000),
        },
    )
    return status
