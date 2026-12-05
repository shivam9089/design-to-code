"""Langfuse traces for runs (PLAN.md §14).

One trace per run, with the run id as the trace id (both are 32 hex characters), so a run and
its trace link both ways. Inside it: one span per graph step, and one generation per LLM call
with model, tokens, cost and latency. Scores (first / final similarity) are attached to the
trace. A run that pauses and resumes (human in the loop) adds a new root span to the same trace.

What is sent: step names and summaries, model names, token counts, costs, timings, scores and
errors. Prompt and output text only with LANGFUSE_CAPTURE_CONTENT=true. Never images and
never API keys (BYOK keys never reach the tracer at all).

Tracing must never break a run: every call into Langfuse is guarded, and with LANGFUSE_* unset
the tracer is a no-op.
"""

import functools
import logging
from collections.abc import Callable, Sequence
from typing import Any

from app.core.config import Settings
from app.llm.base import Effort, LLMCall, LLMError, LLMImage, LLMProvider, OnText

log = logging.getLogger(__name__)
CONTENT_LIMIT = 20_000  # characters of prompt / output text per generation


def _guarded[F: Callable[..., Any]](fn: F) -> F:
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):  # noqa: ANN202
        try:
            return fn(*args, **kwargs)
        except Exception as e:  # tracing problems are logged, never raised
            log.debug("Langfuse tracing failed in %s: %s", fn.__name__, e)
            return None

    return wrapper  # type: ignore[return-value]


class RunTracer:
    """No-op tracer (the default). LangfuseRunTracer overrides every method."""

    enabled = False

    def start(
        self, *, name: str, input: dict[str, Any], tags: list[str], session_id: str | None
    ) -> None:  # noqa: A002
        pass

    def step_started(self, step: str, label: str, iteration: int | None) -> None:
        pass

    def step_finished(
        self, step: str, summary: str, duration_ms: int, error: str | None = None
    ) -> None:
        pass

    def generation_started(self, step: str, model: str, prompt: str, images: int) -> Any:
        return None

    def generation_finished(
        self, handle: Any, call: LLMCall | None, output: str | None, error: str | None = None
    ) -> None:
        pass

    def finish(
        self, *, output: dict[str, Any], scores: dict[str, float], error: str | None = None
    ) -> None:
        pass

    def flush(self) -> None:
        pass


class LangfuseRunTracer(RunTracer):
    enabled = True

    def __init__(self, client: Any, run_id: str, *, capture_content: bool):
        self.client = client
        self.run_id = run_id
        self.capture = capture_content
        self._root: Any = None
        self._step: Any = None

    def _text(self, text: str | None) -> str | None:
        if not self.capture or text is None:
            return None
        return text if len(text) <= CONTENT_LIMIT else text[:CONTENT_LIMIT] + "\n…(truncated)"

    @_guarded
    def start(
        self, *, name: str, input: dict[str, Any], tags: list[str], session_id: str | None
    ) -> None:  # noqa: A002
        from langfuse import propagate_attributes

        attrs: dict[str, Any] = {"trace_name": "d2c run", "tags": tags}
        if session_id:
            attrs["session_id"] = session_id
        with propagate_attributes(**attrs):
            self._root = self.client.start_observation(
                trace_context={"trace_id": self.run_id},
                name=name,
                as_type="agent",
                input=input,
            )

    @_guarded
    def step_started(self, step: str, label: str, iteration: int | None) -> None:
        if self._root is None:
            return
        kind = {"retrieve": "retriever", "render": "tool", "evaluate": "evaluator"}.get(
            step, "span"
        )
        self._step = self._root.start_observation(
            name=step,
            as_type=kind,
            input={"label": label, "iteration": iteration},
        )

    @_guarded
    def step_finished(
        self, step: str, summary: str, duration_ms: int, error: str | None = None
    ) -> None:
        span, self._step = self._step, None
        if span is None:
            return
        if error:
            span.update(output={"error": error}, level="ERROR", status_message=error[:500])
        else:
            span.update(output={"summary": summary, "duration_ms": duration_ms})
        span.end()

    @_guarded
    def generation_started(self, step: str, model: str, prompt: str, images: int) -> Any:
        parent = self._step or self._root
        if parent is None:
            return None
        return parent.start_observation(
            name=f"llm:{step}",
            as_type="generation",
            model=model,
            input=self._text(prompt),
            metadata={"images": images},
        )

    @_guarded
    def generation_finished(
        self, handle: Any, call: LLMCall | None, output: str | None, error: str | None = None
    ) -> None:
        if handle is None:
            return
        update: dict[str, Any] = {"output": self._text(output)}
        if call is not None:
            u = call.usage
            update |= {
                "model": call.model,  # the model that answered (may be a fallback)
                "usage_details": {
                    "input": u.input_tokens,
                    "output": u.output_tokens,
                    "cache_read_input_tokens": u.cache_read_input_tokens,
                    "cache_creation_input_tokens": u.cache_creation_input_tokens,
                },
                "metadata": {
                    "provider": call.provider,
                    "latency_ms": call.latency_ms,
                    "stop_reason": call.stop_reason,
                    "list_cost_usd": call.list_cost_usd,
                },
            }
            if call.cost_usd is not None:
                update["cost_details"] = {"total": call.cost_usd}
        if error:
            update |= {"level": "ERROR", "status_message": error[:500]}
        handle.update(**update)
        handle.end()

    @_guarded
    def finish(
        self, *, output: dict[str, Any], scores: dict[str, float], error: str | None = None
    ) -> None:
        if self._step is not None:  # a step cut short by a failure
            self.step_finished("", "", 0, error or "interrupted")
        root, self._root = self._root, None
        if root is None:
            return
        if error:
            root.update(output=output, level="ERROR", status_message=error[:500])
        else:
            root.update(output=output)
        for name, value in scores.items():
            root.score_trace(name=name, value=float(value), data_type="NUMERIC")
        root.end()

    @_guarded
    def flush(self) -> None:
        self.client.flush()


class TracingProvider:
    """Wraps an LLMProvider: one generation per call, nested in the current step's span."""

    def __init__(self, inner: LLMProvider, tracer: RunTracer):
        self.inner = inner
        self.tracer = tracer
        self.name = inner.name
        self.model = inner.model

    def _finish(
        self, handle: Any, call: LLMCall | None, output: str | None, error: str | None
    ) -> None:
        self.tracer.generation_finished(handle, call, output, error)

    async def generate_structured(
        self,
        *,
        step: str,
        system: str,
        prompt: str,
        schema: type,
        images: Sequence[LLMImage] = (),
        effort: Effort = "high",
    ):  # noqa: ANN201 - same signature as LLMProvider.generate_structured
        handle = self.tracer.generation_started(step, self.model, prompt, len(images))
        try:
            result, call = await self.inner.generate_structured(
                step=step, system=system, prompt=prompt, schema=schema, images=images, effort=effort
            )
        except LLMError as e:
            self._finish(handle, e.call, None, f"{e.kind}: {e}")
            raise
        except BaseException as e:
            self._finish(handle, None, None, f"{type(e).__name__}: {e}")
            raise
        self._finish(handle, call, result.model_dump_json(), None)
        return result, call

    async def stream_text(
        self,
        *,
        step: str,
        system: str,
        prompt: str,
        images: Sequence[LLMImage] = (),
        effort: Effort = "high",
        on_text: OnText | None = None,
    ) -> tuple[str, LLMCall]:
        handle = self.tracer.generation_started(step, self.model, prompt, len(images))
        try:
            text, call = await self.inner.stream_text(
                step=step,
                system=system,
                prompt=prompt,
                images=images,
                effort=effort,
                on_text=on_text,
            )
        except LLMError as e:
            self._finish(handle, e.call, None, f"{e.kind}: {e}")
            raise
        except BaseException as e:
            self._finish(handle, None, None, f"{type(e).__name__}: {e}")
            raise
        self._finish(handle, call, text, None)
        return text, call


# --- client --------------------------------------------------------------------------------

_client: Any = None
_client_key: tuple | None = None


def langfuse_configured(settings: Settings) -> bool:
    return bool(
        settings.langfuse_public_key
        and settings.langfuse_secret_key
        and settings.langfuse_secret_key.get_secret_value()
    )


def get_client(settings: Settings) -> Any:
    """The shared Langfuse client, or None when tracing is off or the SDK fails to start."""
    global _client, _client_key
    if not langfuse_configured(settings):
        return None
    key = (settings.langfuse_public_key, settings.langfuse_host)
    if _client is not None and _client_key == key:
        return _client
    try:
        from langfuse import Langfuse

        _client = Langfuse(
            public_key=settings.langfuse_public_key,
            secret_key=settings.langfuse_secret_key.get_secret_value(),  # type: ignore[union-attr]
            host=settings.langfuse_host,
            environment=settings.langfuse_environment,
        )
        _client_key = key
    except Exception as e:
        log.warning("Langfuse tracing is off: %s", e)
        _client = None
    return _client


def tracer_for_run(settings: Settings, run_id: str, *, byok: bool = False) -> RunTracer:
    """Runs on a visitor's key (BYOK) are traced without content: their designs and code are
    theirs, so only timings, tokens and scores reach Langfuse."""
    client = get_client(settings)
    if client is None:
        return RunTracer()
    capture = settings.langfuse_capture_content and not byok
    return LangfuseRunTracer(client, run_id, capture_content=capture)


def trace_url(settings: Settings, run_id: str) -> str | None:
    """Link to the run's trace for the UI (the browser-facing Langfuse address)."""
    if not langfuse_configured(settings):
        return None
    base = (settings.langfuse_public_url or settings.langfuse_host).rstrip("/")
    return f"{base}/project/{settings.langfuse_project_id}/traces/{run_id}"
