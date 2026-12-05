"""Google Gemini adapter (official `google-genai` SDK, Interactions API).

Notes:
- Uses `client.aio.interactions.create(..., stream=True)`, the API Google's docs now use.
- JSON output uses `response_format={"type": "text", "mime_type": "application/json", ...}`.
- Thinking depth is `generation_config.thinking_level`; allowed levels differ per model.
- Free tier: $0, rate-limited, and Google may use the content to improve its products.
"""

import asyncio
import base64
import copy
import logging
import time
from collections.abc import Sequence
from typing import Any, Literal

from google import genai
from google.genai import _interactions_errors as interactions_errors
from google.genai import errors as genai_errors
from google.genai import types as genai_types
from google.genai._gaos.errors import GenAiError
from pydantic import ValidationError

from app.llm.base import (
    Effort,
    LLMAuthError,
    LLMCall,
    LLMError,
    LLMImage,
    LLMOutputError,
    LLMRateLimitError,
    LLMTruncatedError,
    LLMUnavailableError,
    OnText,
    T,
    Usage,
)
from app.llm.pricing import cost_usd

log = logging.getLogger(__name__)

STRUCTURED_MAX_TOKENS = 32_000
STREAM_MAX_TOKENS = 64_000

# The SDK raises HTTP errors from two exception families, depending on where they occur.
_SDK_HTTP_ERRORS = (GenAiError, interactions_errors.APIStatusError)
_SDK_CONNECTION_ERRORS = (interactions_errors.APIConnectionError,)

# After a model is overloaded or rate-limited, skip it for this long (shared across runs,
# since Gemini limits are per project).
MODEL_COOLDOWN_SECONDS = 300
_cooldown_until: dict[str, float] = {}

# When every candidate model is busy, wait and try the list once more (free-tier demand spikes
# are usually short). Only applies while nothing has been streamed.
BUSY_RETRY_DELAY_SECONDS = 20.0
BUSY_RETRIES = 1

# A stream that sends nothing (no event at all) for this long is treated as unavailable. Without
# it a dropped connection can hang a run forever (an eval run sat in `analyze` for 11 hours).
# Generous, because thinking can be quiet for a while before the first delta.
STREAM_IDLE_TIMEOUT_SECONDS = 300.0

# Error codes in a stream "error" event that mean "try later" rather than "bad request".
_UNAVAILABLE_CODES = {"unavailable", "internal", "503", "500", "deadline_exceeded", "504"}
_RATE_LIMIT_CODES = {"resource_exhausted", "429"}
_BUSY_HINTS = ("high demand", "overloaded", "try again later")


def stream_error(model: str, code: str | None, message: str | None) -> LLMError:
    """Maps an in-stream error event to the same typed errors as HTTP errors."""
    code_l = (code or "").lower()
    text = message or "unknown error"
    if code_l in _RATE_LIMIT_CODES:
        return LLMRateLimitError(f"Gemini rate limit reached for {model}: {text}")
    if code_l in _UNAVAILABLE_CODES or any(h in text.lower() for h in _BUSY_HINTS):
        return LLMUnavailableError(
            f"Gemini {model} is busy or unavailable right now. Try again in a few minutes."
        )
    return LLMError(f"Gemini error: {text}")


# Keep the SDK's own retries short, so a fallback model gets a chance quickly.
_RETRY = genai_types.HttpRetryOptions(attempts=2, initial_delay=2.0, max_delay=8.0)

# Thinking levels each model accepts (Gemini "Thinking" docs).
THINKING_LEVELS: dict[str, tuple[str, ...]] = {
    "gemini-3.8-flash": ("low", "medium", "high"),
    "gemini-3.6-flash": ("minimal", "low", "medium", "high"),
    "gemini-3.5-flash-lite": ("minimal", "low", "medium", "high"),
    "gemini-3.1-flash-lite": ("minimal", "low", "medium", "high"),
    "gemini-4-hydrogen": ("low", "medium", "high", "xhigh"),
}


def thinking_level(model: str, effort: Effort) -> str | None:
    """Maps our effort scale onto the model's levels (None → use the model default)."""
    levels = THINKING_LEVELS.get(model)
    if not levels:
        return None
    if effort in levels:
        return effort
    if effort in ("xhigh", "max"):
        return levels[-1]  # the model's highest level
    return None


def inline_refs(schema: dict[str, Any]) -> dict[str, Any]:
    """Replaces `$ref`s with their `$defs` targets (our schemas are not recursive)."""
    schema = copy.deepcopy(schema)
    defs = schema.pop("$defs", {})

    def resolve(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                return resolve(defs[node["$ref"].split("/")[-1]])
            return {k: resolve(v) for k, v in node.items()}
        if isinstance(node, list):
            return [resolve(v) for v in node]
        return node

    return resolve(schema)


class GeminiProvider:
    name = "gemini"

    def __init__(
        self,
        model: str,
        api_key: str | None = None,
        tier: Literal["free", "paid"] = "free",
        fallback_models: Sequence[str] = (),
        client: genai.Client | None = None,
        busy_retry_delay: float | None = None,  # None → BUSY_RETRY_DELAY_SECONDS
        busy_retries: int = BUSY_RETRIES,
        idle_timeout: float = STREAM_IDLE_TIMEOUT_SECONDS,
    ):
        self.model = model
        self._idle_timeout = idle_timeout
        self._busy_retry_delay = busy_retry_delay
        self._busy_retries = busy_retries
        self.tier = tier
        self.fallback_models = [m for m in fallback_models if m and m != model]
        self._client = client or genai.Client(
            api_key=api_key, http_options=genai_types.HttpOptions(retry_options=_RETRY)
        )

    async def check_key(self) -> None:
        try:
            await asyncio.wait_for(self._client.aio.models.get(model=self.model), timeout=15)
        except genai_errors.APIError as e:
            if e.code in (400, 401, 403):  # an invalid key is a 400 "API key not valid"
                raise LLMAuthError("The Gemini API key was rejected.") from e
            if e.code == 404:
                raise LLMAuthError(f"{self.model} isn't available to this key.") from e
            if e.code == 429:
                raise LLMRateLimitError("This key is rate limited right now.") from e
            raise LLMUnavailableError(f"Gemini error {e.code} while checking the key.") from e
        except (TimeoutError, *_SDK_CONNECTION_ERRORS) as e:
            raise LLMUnavailableError("Could not reach the Gemini API.") from e

    def build_request(
        self,
        *,
        system: str,
        prompt: str,
        images: Sequence[LLMImage],
        effort: Effort,
        max_tokens: int,
        output_schema: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        # Gemini docs: for a single image, put the text prompt before the image.
        content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
        content += [
            {
                "type": "image",
                "data": base64.b64encode(img.data).decode("ascii"),
                "mime_type": img.media_type,
            }
            for img in images
        ]
        generation_config: dict[str, Any] = {"max_output_tokens": max_tokens}
        if level := thinking_level(self.model, effort):
            generation_config["thinking_level"] = level

        request: dict[str, Any] = {
            "model": self.model,
            "system_instruction": system,
            "input": content,
            "generation_config": generation_config,
            "stream": True,
            "_effort": effort,  # internal: used to pick thinking levels for fallback models
        }
        if output_schema is not None:
            request["response_format"] = {
                "type": "text",
                "mime_type": "application/json",
                "schema": inline_refs(output_schema),
            }
        return request

    def _usage(self, usage: Any) -> Usage:
        if usage is None:
            return Usage()
        total_in = usage.total_input_tokens or 0
        cached = usage.total_cached_tokens or 0
        return Usage(
            input_tokens=max(0, total_in - cached),
            # Thinking tokens are billed at the output rate.
            output_tokens=(usage.total_output_tokens or 0) + (usage.total_thought_tokens or 0),
            cache_read_input_tokens=cached,
        )

    async def _run(
        self, step: str, request: dict[str, Any], on_text: OnText | None = None
    ) -> tuple[str, LLMCall]:
        """Runs the request, moving to a fallback model if the current one is overloaded or
        rate-limited, but only while no output has been streamed yet. If every model is busy,
        waits and tries them all once more."""
        candidates = [self.model, *self.fallback_models]
        # Skip models that recently failed (they'd waste time on retries), but always keep the
        # last candidate so there is something to try.
        now = time.monotonic()
        models = [m for m in candidates[:-1] if _cooldown_until.get(m, 0) <= now]
        models.append(candidates[-1])
        for attempt in range(self._busy_retries + 1):
            try:
                return await self._run_models(step, request, models, on_text)
            except (LLMUnavailableError, LLMRateLimitError) as e:
                if attempt == self._busy_retries or getattr(e, "streamed", False):
                    raise
                delay = self._busy_retry_delay
                if delay is None:
                    delay = BUSY_RETRY_DELAY_SECONDS * (attempt + 1)  # 20 s, 40 s, …
                log.warning("All Gemini models busy; retrying in %.0f s", delay)
                await asyncio.sleep(delay)
                models = candidates  # after waiting, give every model another chance
        raise AssertionError("unreachable")

    async def _run_models(
        self,
        step: str,
        request: dict[str, Any],
        models: list[str],
        on_text: OnText | None,
    ) -> tuple[str, LLMCall]:
        for i, model in enumerate(models):
            # Thinking levels differ per model, so recompute them for each attempt.
            config = {
                k: v for k, v in request["generation_config"].items() if k != "thinking_level"
            }
            if level := thinking_level(model, request["_effort"]):
                config["thinking_level"] = level
            attempt = {**request, "model": model, "generation_config": config}
            streamed = False

            async def tracking(text: str) -> None:
                # Only text forwarded to a listener makes a retry unsafe (it would be sent
                # twice). Structured calls have no listener, so they can always retry.
                nonlocal streamed
                if on_text is not None:
                    streamed = True
                    await on_text(text)

            try:
                return await self._run_once(step, model, attempt, tracking)
            except (LLMUnavailableError, LLMRateLimitError) as e:
                _cooldown_until[model] = time.monotonic() + MODEL_COOLDOWN_SECONDS
                if streamed:
                    e.streamed = True  # type: ignore[attr-defined] - retrying would duplicate text
                    raise
                if i == len(models) - 1:
                    raise
                log.warning(
                    "Gemini %s unavailable (%s); falling back to %s", model, e, models[i + 1]
                )
        raise AssertionError("unreachable")

    async def _run_once(
        self, step: str, model: str, request: dict[str, Any], on_text: OnText
    ) -> tuple[str, LLMCall]:
        request = {k: v for k, v in request.items() if not k.startswith("_")}
        started = time.perf_counter()
        parts: list[str] = []
        usage = Usage()
        status: str | None = None
        interaction_id: str | None = None
        loop = asyncio.get_running_loop()
        try:
            async with asyncio.timeout(self._idle_timeout) as idle:
                stream = await self._client.aio.interactions.create(**request)
                async for event in stream:
                    idle.reschedule(loop.time() + self._idle_timeout)
                    kind = getattr(event, "event_type", None)
                    if kind == "step.delta":
                        delta = event.delta
                        if getattr(delta, "type", None) == "text" and delta.text:
                            parts.append(delta.text)
                            await on_text(delta.text)
                    elif kind == "interaction.completed":
                        interaction = event.interaction
                        # With automatic continuation, each hop ends with its own completed
                        # event and reports only its own usage, so usage is summed across hops.
                        hop = self._usage(interaction.usage)
                        usage = Usage(
                            input_tokens=usage.input_tokens + hop.input_tokens,
                            output_tokens=usage.output_tokens + hop.output_tokens,
                            cache_read_input_tokens=usage.cache_read_input_tokens
                            + hop.cache_read_input_tokens,
                        )
                        status, interaction_id = interaction.status, interaction.id
                    elif kind == "error":
                        error = getattr(event, "error", None)
                        raise stream_error(
                            model, getattr(error, "code", None), getattr(error, "message", None)
                        )
        except TimeoutError as e:
            raise LLMUnavailableError(
                f"Gemini {model} stopped responding (nothing for {self._idle_timeout:.0f} s)."
            ) from e
        except _SDK_HTTP_ERRORS as e:
            status_code = getattr(e, "status_code", None)
            detail = getattr(e, "message", None) or str(e)
            if status_code in (401, 403):
                raise LLMAuthError("The Gemini API key was rejected.") from e
            if status_code == 429:
                raise LLMRateLimitError(
                    f"Gemini rate limit reached for {model} (the free tier has low per-minute "
                    "and per-day limits). Wait a minute and try again."
                ) from e
            if status_code is not None and status_code >= 500:
                raise LLMUnavailableError(
                    f"Gemini {model} is busy or unavailable right now ({status_code}). "
                    "Try again in a few minutes."
                ) from e
            raise LLMError(f"Gemini API error {status_code}: {detail}") from e
        except _SDK_CONNECTION_ERRORS as e:
            raise LLMUnavailableError("Could not reach the Gemini API.") from e

        call = LLMCall(
            step=step,
            provider=self.name,
            model=model,
            usage=usage,
            cost_usd=0.0 if self.tier == "free" else cost_usd(model, usage),
            list_cost_usd=cost_usd(model, usage),
            latency_ms=int((time.perf_counter() - started) * 1000),
            stop_reason=status,
            request_id=interaction_id,
        )
        if status == "incomplete":
            raise LLMTruncatedError("The output hit the max_output_tokens limit.", call)
        if status != "completed":
            raise LLMError(f"Gemini interaction ended with status '{status}'.", call)
        return "".join(parts), call

    async def generate_structured(
        self,
        *,
        step: str,
        system: str,
        prompt: str,
        schema: type[T],
        images: Sequence[LLMImage] = (),
        effort: Effort = "high",
    ) -> tuple[T, LLMCall]:
        request = self.build_request(
            system=system,
            prompt=prompt,
            images=images,
            effort=effort,
            max_tokens=STRUCTURED_MAX_TOKENS,
            output_schema=schema.model_json_schema(),
        )
        text, call = await self._run(step, request)
        try:
            return schema.model_validate_json(text), call
        except ValidationError as e:
            raise LLMOutputError(f"Output did not match {schema.__name__}: {e}", call) from e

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
        request = self.build_request(
            system=system, prompt=prompt, images=images, effort=effort, max_tokens=STREAM_MAX_TOKENS
        )
        return await self._run(step, request, on_text)
