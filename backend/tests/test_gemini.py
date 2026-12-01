from types import SimpleNamespace

import httpx
import pytest
from google.genai._gaos.errors import GenAiError
from pydantic import SecretStr

from app.agent.schemas import LayoutAnalysis
from app.core.config import Settings
from app.llm.base import LLMError, LLMImage, LLMRateLimitError, LLMTruncatedError
from app.llm.gemini_provider import GeminiProvider, inline_refs, thinking_level
from app.llm.registry import get_provider
from tests.fakes import sample_analysis

IMAGE = LLMImage(media_type="image/png", data=b"\x89PNG fake")


def delta(text: str):
    return SimpleNamespace(event_type="step.delta", delta=SimpleNamespace(type="text", text=text))


def completed(status: str = "completed", inp: int = 1000, out: int = 200, thought: int = 50):
    usage = SimpleNamespace(
        total_input_tokens=inp,
        total_cached_tokens=100,
        total_output_tokens=out,
        total_thought_tokens=thought,
    )
    return SimpleNamespace(
        event_type="interaction.completed",
        interaction=SimpleNamespace(status=status, id="int_1", usage=usage),
    )


class FakeStream:
    def __init__(self, events):
        self._events = events

    def __aiter__(self):
        async def gen():
            for e in self._events:
                yield e

        return gen()


class FakeClient:
    """Mimics `genai.Client().aio.interactions.create(...)`."""

    def __init__(self, events=None, error: Exception | None = None):
        self.requests: list[dict] = []

        async def create(**kwargs):
            self.requests.append(kwargs)
            if error:
                raise error
            return FakeStream(events or [])

        self.aio = SimpleNamespace(interactions=SimpleNamespace(create=create))


def test_request_shape():
    provider = GeminiProvider("gemini-3.8-flash", client=FakeClient())
    req = provider.build_request(
        system="sys",
        prompt="analyze",
        images=[IMAGE],
        effort="high",
        max_tokens=1000,
        output_schema=LayoutAnalysis.model_json_schema(),
    )
    assert req["model"] == "gemini-3.8-flash" and req["stream"] is True
    assert req["system_instruction"] == "sys"
    assert req["input"][0] == {"type": "text", "text": "analyze"}  # text before the image
    assert req["input"][1]["type"] == "image" and req["input"][1]["mime_type"] == "image/png"
    assert req["generation_config"] == {"max_output_tokens": 1000, "thinking_level": "high"}
    fmt = req["response_format"]
    assert fmt["mime_type"] == "application/json"
    assert "$defs" not in fmt["schema"] and "$ref" not in str(fmt["schema"])


def test_thinking_level_mapping():
    assert thinking_level("gemini-3.8-flash", "medium") == "medium"
    assert thinking_level("gemini-3.8-flash", "max") == "high"  # highest it supports
    assert thinking_level("gemini-4-hydrogen", "xhigh") == "xhigh"
    assert thinking_level("some-future-model", "high") is None  # use the model default


def test_inline_refs_resolves_nested_models():
    schema = inline_refs(LayoutAnalysis.model_json_schema())
    bbox = schema["properties"]["sections"]["items"]["properties"]["bbox"]
    assert bbox["properties"]["x"]["type"] == "number"


async def test_streams_text_and_sums_usage_across_continuation_hops():
    seen: list[str] = []

    async def on_text(t: str) -> None:
        seen.append(t)

    events = [
        delta("export default "),
        completed(status="requires_continuation"),
        delta("function App() {}"),
        completed(),
    ]
    provider = GeminiProvider("gemini-3.8-flash", client=FakeClient(events))
    text, call = await provider.stream_text(
        step="generate", system="s", prompt="p", on_text=on_text
    )

    assert text == "export default function App() {}" == "".join(seen)
    assert call.usage.input_tokens == 2 * 900  # cached tokens are counted separately
    assert call.usage.cache_read_input_tokens == 200
    assert call.usage.output_tokens == 2 * 250  # thinking tokens bill as output
    assert call.cost_usd == 0.0  # free tier


async def test_paid_tier_is_costed():
    provider = GeminiProvider("gemini-3.8-flash", tier="paid", client=FakeClient([completed()]))
    _, call = await provider.stream_text(step="generate", system="s", prompt="p")
    assert call.cost_usd and call.cost_usd > 0


async def test_structured_output():
    events = [delta(sample_analysis().model_dump_json()), completed()]
    provider = GeminiProvider("gemini-3.8-flash", client=FakeClient(events))
    analysis, _ = await provider.generate_structured(
        step="analyze", system="s", prompt="p", schema=LayoutAnalysis, images=[IMAGE]
    )
    assert analysis.page_type == "pricing page"


async def test_incomplete_and_error_events():
    provider = GeminiProvider("gemini-3.8-flash", client=FakeClient([completed("incomplete")]))
    with pytest.raises(LLMTruncatedError):
        await provider.stream_text(step="generate", system="s", prompt="p")

    error_event = SimpleNamespace(event_type="error", error=SimpleNamespace(message="boom"))
    provider = GeminiProvider("gemini-3.8-flash", client=FakeClient([error_event]))
    with pytest.raises(LLMError, match="boom"):
        await provider.stream_text(step="generate", system="s", prompt="p")


async def test_rate_limit_is_mapped():
    response = httpx.Response(429, request=httpx.Request("POST", "https://example.test"))
    provider = GeminiProvider(
        "gemini-3.8-flash", client=FakeClient(error=GenAiError("quota", response))
    )
    with pytest.raises(LLMRateLimitError, match="free tier"):
        await provider.stream_text(step="generate", system="s", prompt="p")


def test_registry_picks_gemini_with_default_model():
    settings = Settings(_env_file=None, llm_provider="gemini", gemini_api_key=SecretStr("k"))
    provider = get_provider(settings)
    assert provider.name == "gemini" and provider.model == "gemini-3.8-flash"
    assert settings.server_key_configured
