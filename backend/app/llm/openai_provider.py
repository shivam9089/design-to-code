"""OpenAI adapter (official `openai` SDK, Responses API). Phase 9, PLAN.md §7.4.

Notes (GPT-6 family, December 2026):
- `client.responses.stream(...)`; structured outputs through `text_format=<pydantic model>` (the
  SDK turns it into a strict JSON schema and parses the result).
- Reasoning depth is `reasoning.effort`; the GPT-6 models accept low/medium/high/xhigh/max,
  the same scale as ours, so efforts pass through unchanged.
- Screenshots go in as `input_image` data URLs with `detail: "high"`.
- Prompt caching is automatic for repeated prefixes (system prompt + screenshot), billed at
  the cached-input rate; no explicit breakpoints are set.
- A 429 with `insufficient_quota` means the account has no credit: reported as a key problem,
  not a rate limit, because waiting won't fix it.
"""

import base64
import time
from collections.abc import Sequence
from typing import Any

import openai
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
    LLMUnavailableError,
    OnText,
    T,
    Usage,
)
from app.llm.pricing import cost_usd

STRUCTURED_MAX_TOKENS = 32_000
STREAM_MAX_TOKENS = 64_000

# `read` is the longest silence allowed between streamed events (a stalled connection fails
# instead of hanging the run); reasoning can be quiet for a while before the first delta.
TIMEOUT = openai.Timeout(900.0, connect=15.0, read=300.0)


def _image_part(image: LLMImage) -> dict[str, Any]:
    data = base64.b64encode(image.data).decode("ascii")
    return {
        "type": "input_image",
        "image_url": f"data:{image.media_type};base64,{data}",
        "detail": "high",
    }


class OpenAIProvider:
    name = "openai"

    def __init__(self, model: str, api_key: str | None = None, client: Any = None):
        self.model = model
        self._client = client or openai.AsyncOpenAI(api_key=api_key, timeout=TIMEOUT)

    def build_request(
        self,
        *,
        system: str,
        prompt: str,
        images: Sequence[LLMImage],
        effort: Effort,
        max_tokens: int,
    ) -> dict[str, Any]:
        # Images first, then the text: the system prompt + screenshot prefix stays identical
        # across a run's calls, so later calls read it from the prompt cache.
        content: list[dict[str, Any]] = [_image_part(img) for img in images]
        content.append({"type": "input_text", "text": prompt})
        return {
            "model": self.model,
            "instructions": system,
            "input": [{"role": "user", "content": content}],
            "reasoning": {"effort": effort},
            "max_output_tokens": max_tokens,
            "store": False,  # no server-side copy of the conversation
        }

    async def check_key(self) -> None:
        try:
            await self._client.models.retrieve(self.model, timeout=15)
        except openai.AuthenticationError as e:
            raise LLMAuthError("The OpenAI API key was rejected.") from e
        except openai.PermissionDeniedError as e:
            raise LLMAuthError(f"This key can't use {self.model}.") from e
        except openai.NotFoundError as e:
            raise LLMAuthError(f"{self.model} isn't available to this key.") from e
        except openai.RateLimitError as e:
            raise _rate_limit(e) from e
        except openai.APIStatusError as e:
            raise LLMError(f"OpenAI API error {e.status_code} while checking the key.") from e
        except openai.APIConnectionError as e:
            raise LLMUnavailableError("Could not reach the OpenAI API.") from e

    async def _run(
        self,
        step: str,
        request: dict[str, Any],
        on_text: OnText | None = None,
        text_format: type[T] | None = None,
    ) -> tuple[Any, LLMCall]:
        started = time.perf_counter()
        kwargs = {**request, **({"text_format": text_format} if text_format else {})}
        try:
            async with self._client.responses.stream(**kwargs) as stream:
                async for event in stream:
                    if event.type == "response.output_text.delta" and on_text is not None:
                        await on_text(event.delta)
                    elif event.type == "error":
                        raise LLMUnavailableError(f"OpenAI stream error: {event.message}")
                response = await stream.get_final_response()
        except ValidationError as e:
            # The SDK parses structured output itself; usage is lost when that fails.
            call = self._call(step, self.model, None, None, started)
            raise LLMOutputError(f"Output did not match {text_format.__name__}: {e}", call) from e
        except openai.AuthenticationError as e:
            raise LLMAuthError("The OpenAI API key was rejected.") from e
        except openai.PermissionDeniedError as e:
            raise LLMAuthError(f"The API key can't use this model: {e.message}") from e
        except openai.RateLimitError as e:
            raise _rate_limit(e) from e
        except openai.InternalServerError as e:
            raise LLMUnavailableError(
                f"OpenAI is busy or unavailable right now ({e.status_code}). Try again shortly."
            ) from e
        except openai.APIStatusError as e:
            raise LLMError(f"OpenAI API error {e.status_code}: {e.message}") from e
        except (openai.APITimeoutError, openai.APIConnectionError) as e:
            raise LLMUnavailableError("The OpenAI API stopped responding.") from e

        call = self._call(step, response.model, response.usage, response.status, started)
        call.request_id = response.id
        for item in response.output:
            for part in getattr(item, "content", None) or []:
                if getattr(part, "type", None) == "refusal":
                    raise LLMRefusalError(f"The model declined this request: {part.refusal}", call)
        if response.status == "incomplete":
            reason = getattr(response.incomplete_details, "reason", None)
            if reason == "content_filter":
                raise LLMRefusalError("The output was stopped by OpenAI's content filter.", call)
            raise LLMTruncatedError("The output hit the max_output_tokens limit.", call)
        if response.status != "completed":
            raise LLMError(f"OpenAI response ended with status '{response.status}'.", call)
        if text_format is not None:
            parsed = getattr(response, "output_parsed", None)
            if parsed is None:
                raise LLMOutputError(f"No {text_format.__name__} in the output.", call)
            return parsed, call
        return response.output_text, call

    def _call(self, step: str, model: str, u: Any, status: str | None, started: float) -> LLMCall:
        cached = getattr(getattr(u, "input_tokens_details", None), "cached_tokens", 0) or 0
        usage = Usage(
            # input_tokens includes the cached ones; reasoning tokens are inside output_tokens.
            input_tokens=max(0, (getattr(u, "input_tokens", 0) or 0) - cached),
            output_tokens=getattr(u, "output_tokens", 0) or 0,
            cache_read_input_tokens=cached,
        )
        price = cost_usd(model, usage)
        return LLMCall(
            step=step,
            provider=self.name,
            model=model,
            usage=usage,
            cost_usd=price,
            list_cost_usd=price,
            latency_ms=int((time.perf_counter() - started) * 1000),
            stop_reason=status,
        )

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
        )
        return await self._run(step, request, text_format=schema)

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


def _rate_limit(e: openai.RateLimitError) -> LLMError:
    if getattr(e, "code", None) == "insufficient_quota" or "insufficient_quota" in str(e):
        return LLMAuthError("This OpenAI account has no credit left (insufficient_quota).")
    return LLMRateLimitError("Rate limited by the OpenAI API. Try again shortly.")
