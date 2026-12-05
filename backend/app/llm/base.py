from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Literal, Protocol, TypeVar

from pydantic import BaseModel

Effort = Literal["low", "medium", "high", "xhigh", "max"]
OnText = Callable[[str], Awaitable[None]]
T = TypeVar("T", bound=BaseModel)


@dataclass(frozen=True)
class LLMImage:
    media_type: Literal["image/png", "image/jpeg", "image/webp"]
    data: bytes


class Usage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_input_tokens: int = 0
    cache_creation_input_tokens: int = 0


class LLMCall(BaseModel):
    """One model call, for cost/latency tracking. Never contains prompts or keys."""

    step: str
    provider: str
    model: str
    usage: Usage
    cost_usd: float | None  # None when the model has no known price
    # What the call costs at the paid list price. Equals cost_usd, except on free tiers
    # (cost $0), where it shows what the same work would cost on a paid plan.
    list_cost_usd: float | None = None
    latency_ms: int
    stop_reason: str | None
    request_id: str | None = None


class LLMError(Exception):
    """Base class. `call` is set when the request reached the model (it was billed)."""

    kind = "llm_error"

    def __init__(self, message: str, call: LLMCall | None = None):
        super().__init__(message)
        self.call = call


class LLMAuthError(LLMError):
    kind = "auth"


class LLMRateLimitError(LLMError):
    kind = "rate_limited"


class LLMUnavailableError(LLMError):
    """The provider is overloaded or erroring (5xx); retrying later or elsewhere may work."""

    kind = "unavailable"


class LLMRefusalError(LLMError):
    kind = "refusal"


class LLMTruncatedError(LLMError):
    kind = "truncated"


class LLMOutputError(LLMError):
    """The model answered, but the output didn't match the expected format."""

    kind = "invalid_output"


class LLMProvider(Protocol):
    name: str
    model: str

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
        """Returns output validated against `schema`."""
        ...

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
        """Streams text chunks to `on_text` and returns the full text."""
        ...

    async def check_key(self) -> None:
        """A cheap call (no tokens) that fails with LLMAuthError for a bad key or a model the
        key can't use, before a run starts on a visitor's key (BYOK)."""
        ...
