"""Claude adapter (official Anthropic SDK).

Model notes (Claude Opus 5.5 and the other current models):
- Thinking is always on: the `thinking` parameter is omitted; depth is set with
  `output_config.effort`.
- Forced tool_choice and assistant prefill are not used; JSON comes from structured outputs.
- Server-side refusal fallbacks are requested with `fallbacks="default"`. Models without
  fallback support simply run the request alone.
"""

import base64
import time
from collections.abc import Sequence
from typing import Any

import anthropic
from pydantic import ValidationError

from app.llm.base import (
    Effort,
    LLMAuthError,
    LLMCall,
    LLMError,
    LLMImage,
    LLMOutputError,
    LLMRateLimitError,
    LLMRefusalError,
    LLMTruncatedError,
    OnText,
    T,
    Usage,
)
from app.llm.pricing import cost_usd

FALLBACK_BETA = "server-side-fallback-2026-07-01"
STRUCTURED_MAX_TOKENS = 32_000
STREAM_MAX_TOKENS = 64_000


def _image_block(image: LLMImage) -> dict[str, Any]:
    return {
        "type": "image",
        "source": {
            "type": "base64",
            "media_type": image.media_type,
            "data": base64.standard_b64encode(image.data).decode("ascii"),
        },
    }


class AnthropicProvider:
    name = "anthropic"

    def __init__(
        self,
        model: str,
        api_key: str | None = None,
        client: anthropic.AsyncAnthropic | None = None,
    ):
        self.model = model
        # api_key=None lets the SDK resolve credentials (ANTHROPIC_API_KEY, `ant auth login`, ...).
        self._client = client or anthropic.AsyncAnthropic(api_key=api_key)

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
        content: list[dict[str, Any]] = [_image_block(img) for img in images]
        if content:
            # Cache the stable prefix (system prompt + screenshot): every later step and loop
            # iteration on the same run reads it from the cache instead of paying full price.
            content[-1]["cache_control"] = {"type": "ephemeral"}
        content.append({"type": "text", "text": prompt})

        output_config: dict[str, Any] = {"effort": effort}
        if output_schema is not None:
            output_config["format"] = {"type": "json_schema", "schema": output_schema}

        return {
            "model": self.model,
            "max_tokens": max_tokens,
            "system": system,
            "messages": [{"role": "user", "content": content}],
            "output_config": output_config,
            "betas": [FALLBACK_BETA],
            "fallbacks": "default",
        }

    async def check_key(self) -> None:
        try:
            await self._client.models.retrieve(self.model, timeout=15)
        except anthropic.AuthenticationError as e:
            raise LLMAuthError("The Anthropic API key was rejected.") from e
        except anthropic.PermissionDeniedError as e:
            raise LLMAuthError(f"This key can't use {self.model}.") from e
        except anthropic.NotFoundError as e:
            raise LLMAuthError(f"{self.model} isn't available to this key.") from e
        except anthropic.RateLimitError as e:
            raise LLMRateLimitError("This key is rate limited right now. Try again shortly.") from e
        except anthropic.APIStatusError as e:
            raise LLMError(f"Anthropic API error {e.status_code} while checking the key.") from e
        except anthropic.APIConnectionError as e:
            raise LLMError("Could not reach the Anthropic API.") from e

    async def _run(
        self, step: str, request: dict[str, Any], on_text: OnText | None = None
    ) -> tuple[str, LLMCall]:
        started = time.perf_counter()
        try:
            async with self._client.beta.messages.stream(**request) as stream:
                async for chunk in stream.text_stream:
                    if on_text is not None:
                        await on_text(chunk)
                message = await stream.get_final_message()
        except anthropic.AuthenticationError as e:
            raise LLMAuthError("The Anthropic API key was rejected.") from e
        except anthropic.PermissionDeniedError as e:
            raise LLMAuthError(f"The API key can't use this model: {e.message}") from e
        except anthropic.RateLimitError as e:
            raise LLMRateLimitError("Rate limited by the Anthropic API. Try again shortly.") from e
        except anthropic.APIStatusError as e:
            raise LLMError(f"Anthropic API error {e.status_code}: {e.message}") from e
        except anthropic.APIConnectionError as e:
            raise LLMError("Could not reach the Anthropic API.") from e

        u = message.usage
        usage = Usage(
            input_tokens=u.input_tokens or 0,
            output_tokens=u.output_tokens or 0,
            cache_read_input_tokens=u.cache_read_input_tokens or 0,
            cache_creation_input_tokens=u.cache_creation_input_tokens or 0,
        )
        call = LLMCall(
            step=step,
            provider=self.name,
            model=message.model,  # may differ from the request if a fallback model answered
            usage=usage,
            cost_usd=cost_usd(message.model, usage),
            list_cost_usd=cost_usd(message.model, usage),
            latency_ms=int((time.perf_counter() - started) * 1000),
            stop_reason=message.stop_reason,
            request_id=getattr(message, "_request_id", None),
        )

        if message.stop_reason == "refusal":
            details = getattr(message, "stop_details", None)
            category = getattr(details, "category", None) if details else None
            raise LLMRefusalError(f"The model declined this request (category: {category}).", call)
        if message.stop_reason == "max_tokens":
            raise LLMTruncatedError("The output hit the max_tokens limit and was cut off.", call)

        text = "".join(block.text for block in message.content if block.type == "text")
        return text, call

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
            system=system,
            prompt=prompt,
            images=images,
            effort=effort,
            max_tokens=STREAM_MAX_TOKENS,
        )
        return await self._run(step, request, on_text)


__all__ = ["AnthropicProvider", "LLMError"]
