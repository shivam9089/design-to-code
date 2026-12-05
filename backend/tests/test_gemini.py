import asyncio
from types import SimpleNamespace

import httpx
import pytest
from google.genai import _interactions_errors as interactions_errors
from google.genai._gaos.errors import GenAiError
from pydantic import SecretStr

from app.agent.schemas import Critique, LayoutAnalysis
from app.core.config import Settings
from app.llm import gemini_provider
from app.llm.base import (
    LLMError,
    LLMImage,
    LLMOutputError,
    LLMRateLimitError,
    LLMTruncatedError,
    LLMUnavailableError,
)
from app.llm.gemini_provider import GeminiProvider, inline_refs, thinking_level
from app.llm.registry import get_provider
from tests.fakes import sample_analysis

IMAGE = LLMImage(media_type="image/png", data=b"\x89PNG fake")


@pytest.fixture(autouse=True)
def no_busy_wait(monkeypatch):
    monkeypatch.setattr(gemini_provider, "BUSY_RETRY_DELAY_SECONDS", 0)


@pytest.fixture(autouse=True)
def reset_cooldowns():
    gemini_provider._cooldown_until.clear()
    yield
    gemini_provider._cooldown_until.clear()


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
    assert provider.fallback_models == ["gemini-3.5-flash-lite"]
    assert settings.server_key_configured


def overloaded() -> Exception:
    """The error the real API returned on 2026-12-02 ("high demand", 503)."""
    response = httpx.Response(503, request=httpx.Request("POST", "https://example.test"))
    return interactions_errors.InternalServerError(
        "gemini-3.8-flash is currently experiencing high demand", response=response, body=None
    )


class PerModelClient:
    """Fails for the listed models (optionally after streaming some text), succeeds otherwise."""

    def __init__(self, fail: dict[str, Exception], stream_before_failing: bool = False):
        self.models: list[str] = []
        self.requests: list[dict] = []

        async def create(**kwargs):
            self.models.append(kwargs["model"])
            self.requests.append(kwargs)
            error = fail.get(kwargs["model"])
            if error and not stream_before_failing:
                raise error

            class Stream:
                def __aiter__(self):
                    async def gen():
                        yield delta("partial ")
                        if error:
                            raise error
                        yield completed()

                    return gen()

            return Stream()

        self.aio = SimpleNamespace(interactions=SimpleNamespace(create=create))


async def test_overloaded_model_falls_back_before_any_output():
    client = PerModelClient(fail={"gemini-3.8-flash": overloaded()})
    provider = GeminiProvider(
        "gemini-3.8-flash", fallback_models=["gemini-3.5-flash-lite"], client=client
    )
    text, call = await provider.stream_text(step="generate", system="s", prompt="p", effort="xhigh")

    assert client.models == ["gemini-3.8-flash", "gemini-3.5-flash-lite"]
    assert call.model == "gemini-3.5-flash-lite" and text == "partial "
    # Thinking level is recomputed for the fallback model; internal keys never reach the SDK.
    assert client.requests[1]["generation_config"]["thinking_level"] == "high"
    assert all("_effort" not in r for r in client.requests)


async def test_no_fallback_once_output_has_streamed():
    client = PerModelClient(fail={"gemini-3.8-flash": overloaded()}, stream_before_failing=True)
    provider = GeminiProvider(
        "gemini-3.8-flash", fallback_models=["gemini-3.5-flash-lite"], client=client
    )
    seen: list[str] = []

    async def listener(text: str) -> None:
        seen.append(text)

    with pytest.raises(LLMUnavailableError, match="busy"):
        await provider.stream_text(step="generate", system="s", prompt="p", on_text=listener)
    assert client.models == ["gemini-3.8-flash"]  # retrying would duplicate streamed text
    assert seen == ["partial "]


async def test_all_models_unavailable_raises_clear_error():
    client = PerModelClient(
        fail={"gemini-3.8-flash": overloaded(), "gemini-3.5-flash-lite": overloaded()}
    )
    provider = GeminiProvider(
        "gemini-3.8-flash",
        fallback_models=["gemini-3.5-flash-lite"],
        client=client,
        busy_retry_delay=0,
    )
    with pytest.raises(LLMUnavailableError) as exc:
        await provider.stream_text(step="generate", system="s", prompt="p")
    assert exc.value.kind == "unavailable"
    # Both models, then (after the wait) both again.
    assert client.models == ["gemini-3.8-flash", "gemini-3.5-flash-lite"] * 2


async def test_overloaded_model_is_skipped_on_the_next_call():
    client = PerModelClient(fail={"gemini-3.8-flash": overloaded()})
    provider = GeminiProvider(
        "gemini-3.8-flash", fallback_models=["gemini-3.5-flash-lite"], client=client
    )
    await provider.stream_text(step="analyze", system="s", prompt="p")
    await provider.stream_text(step="generate", system="s", prompt="p")
    # Second call goes straight to the fallback instead of waiting on the busy model again.
    assert client.models == ["gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-3.5-flash-lite"]


def busy_event(code: str | None = "UNAVAILABLE"):
    """The in-stream error the real API sent on 2026-12-02 for gemini-3.5-flash-lite."""
    return SimpleNamespace(
        event_type="error",
        error=SimpleNamespace(
            code=code,
            message="gemini-3.5-flash-lite is currently experiencing high demand, spikes in "
            "demand are usually temporary. Please try again later.",
        ),
    )


class ScriptedClient:
    """Returns the scripted event lists in order, one per request."""

    def __init__(self, *scripts):
        self.scripts = list(scripts)
        self.models: list[str] = []

        async def create(**kwargs):
            self.models.append(kwargs["model"])
            return FakeStream(self.scripts.pop(0))

        self.aio = SimpleNamespace(interactions=SimpleNamespace(create=create))


@pytest.mark.parametrize("code", ["UNAVAILABLE", None])
async def test_in_stream_busy_error_falls_back(code):
    client = ScriptedClient([busy_event(code)], [delta("ok"), completed()])
    provider = GeminiProvider(
        "gemini-3.8-flash", fallback_models=["gemini-3.5-flash-lite"], client=client
    )
    text, call = await provider.stream_text(step="generate", system="s", prompt="p")
    assert text == "ok" and call.model == "gemini-3.5-flash-lite"


async def test_in_stream_quota_error_is_a_rate_limit():
    client = ScriptedClient([busy_event("RESOURCE_EXHAUSTED")])
    provider = GeminiProvider("gemini-3.8-flash", client=client, busy_retry_delay=0)
    client.scripts.append([busy_event("RESOURCE_EXHAUSTED")])
    with pytest.raises(LLMRateLimitError):
        await provider.stream_text(step="generate", system="s", prompt="p")


async def test_waits_and_retries_when_every_model_is_busy():
    client = ScriptedClient([busy_event()], [busy_event()], [delta("after the spike"), completed()])
    provider = GeminiProvider(
        "gemini-3.8-flash",
        fallback_models=["gemini-3.5-flash-lite"],
        client=client,
        busy_retry_delay=0,
    )
    text, call = await provider.stream_text(step="generate", system="s", prompt="p")
    assert text == "after the spike"
    # The retry starts again from the main model, even though it is cooling down.
    assert client.models == ["gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-3.8-flash"]


async def test_structured_calls_retry_even_after_partial_output():
    # Partial JSON never reached anyone, so a busy error mid-stream can fall back / retry.
    client = PerModelClient(fail={"gemini-3.8-flash": overloaded()}, stream_before_failing=True)
    provider = GeminiProvider(
        "gemini-3.8-flash", fallback_models=["gemini-3.5-flash-lite"], client=client
    )
    with pytest.raises(LLMOutputError):  # the fake's "partial " text is not valid JSON
        await provider.generate_structured(step="analyze", system="s", prompt="p", schema=Critique)
    assert client.models == ["gemini-3.8-flash", "gemini-3.5-flash-lite"]


class StallingStream:
    """Sends the given events, then goes silent forever (a dropped connection)."""

    def __init__(self, events):
        self._events = events

    def __aiter__(self):
        async def gen():
            for e in self._events:
                yield e
            await asyncio.Event().wait()

        return gen()


async def test_silent_stream_times_out_and_falls_back():
    streams = [StallingStream([delta("partial ")]), FakeStream([delta("ok"), completed()])]
    models: list[str] = []

    async def create(**kwargs):
        models.append(kwargs["model"])
        return streams.pop(0)

    client = SimpleNamespace(aio=SimpleNamespace(interactions=SimpleNamespace(create=create)))
    provider = GeminiProvider(
        "gemini-3.8-flash",
        fallback_models=["gemini-3.5-flash-lite"],
        client=client,
        idle_timeout=0.05,
    )
    # No listener, so the partial text reached nobody and the call can move to the next model.
    text, call = await provider.stream_text(step="analyze", system="s", prompt="p")
    assert text == "ok"
    assert call.model == "gemini-3.5-flash-lite"
    assert models == ["gemini-3.8-flash", "gemini-3.5-flash-lite"]


async def test_silent_stream_raises_unavailable():
    client = SimpleNamespace(aio=SimpleNamespace(interactions=SimpleNamespace(create=_stalled)))
    provider = GeminiProvider("gemini-3.8-flash", client=client, idle_timeout=0.05, busy_retries=0)
    with pytest.raises(LLMUnavailableError, match="stopped responding"):
        await provider.stream_text(step="analyze", system="s", prompt="p")


async def _stalled(**_):
    return StallingStream([])
