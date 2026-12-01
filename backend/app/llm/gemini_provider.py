"""Google Gemini adapter (official `google-genai` SDK, Interactions API).

Notes:
- Uses `client.aio.interactions.create(..., stream=True)`, the API Google's docs now use.
- JSON output uses `response_format={"type": "text", "mime_type": "application/json", ...}`.
- Thinking depth is `generation_config.thinking_level`; allowed levels differ per model.
- Free tier: $0, rate-limited, and Google may use the content to improve its products.
"""

import base64
import copy
import time
from collections.abc import Sequence
from typing import Any, Literal

from google import genai
from google.genai._gaos.errors import GenAiError  # SDK base class for HTTP errors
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
    OnText,
    T,
    Usage,
)
from app.llm.pricing import cost_usd

STRUCTURED_MAX_TOKENS = 32_000
STREAM_MAX_TOKENS = 64_000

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
        client: genai.Client | None = None,
    ):
        self.model = model
        self.tier = tier
        self._client = client or genai.Client(api_key=api_key)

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
        started = time.perf_counter()
        parts: list[str] = []
        usage = Usage()
        status: str | None = None
        interaction_id: str | None = None
        try:
            stream = await self._client.aio.interactions.create(**request)
            async for event in stream:
                kind = getattr(event, "event_type", None)
                if kind == "step.delta":
                    delta = event.delta
                    if getattr(delta, "type", None) == "text" and delta.text:
                        parts.append(delta.text)
                        if on_text is not None:
                            await on_text(delta.text)
                elif kind == "interaction.completed":
                    interaction = event.interaction
                    # With automatic continuation, each hop ends with its own completed event
                    # and reports only its own usage, so usage is summed across hops.
                    hop = self._usage(interaction.usage)
                    usage = Usage(
                        input_tokens=usage.input_tokens + hop.input_tokens,
                        output_tokens=usage.output_tokens + hop.output_tokens,
                        cache_read_input_tokens=usage.cache_read_input_tokens
                        + hop.cache_read_input_tokens,
                    )
                    status, interaction_id = interaction.status, interaction.id
                elif kind == "error":
                    message = getattr(event.error, "message", None) or "unknown error"
                    raise LLMError(f"Gemini error: {message}")
        except GenAiError as e:
            if e.status_code in (401, 403):
                raise LLMAuthError("The Gemini API key was rejected.") from e
            if e.status_code == 429:
                raise LLMRateLimitError(
                    "Gemini rate limit reached (the free tier has low per-minute and "
                    "per-day limits). Wait a minute and try again."
                ) from e
            raise LLMError(f"Gemini API error {e.status_code}: {e.message}") from e

        call = LLMCall(
            step=step,
            provider=self.name,
            model=self.model,
            usage=usage,
            cost_usd=0.0 if self.tier == "free" else cost_usd(self.model, usage),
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
