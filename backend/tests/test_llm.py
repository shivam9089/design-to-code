from types import SimpleNamespace

import pytest

from app.agent.schemas import LayoutAnalysis
from app.llm.anthropic_provider import FALLBACK_BETA, AnthropicProvider
from app.llm.base import LLMImage, LLMOutputError, LLMRefusalError, LLMTruncatedError, Usage
from app.llm.pricing import cost_usd
from tests.fakes import sample_analysis


class FakeStream:
    def __init__(self, message, chunks):
        self._message, self._chunks = message, chunks

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    @property
    def text_stream(self):
        async def gen():
            for chunk in self._chunks:
                yield chunk

        return gen()

    async def get_final_message(self):
        return self._message


class FakeClient:
    """Mimics `AsyncAnthropic().beta.messages.stream(...)`."""

    def __init__(self, text: str, stop_reason: str = "end_turn"):
        self.requests: list[dict] = []
        message = SimpleNamespace(
            model="claude-haiku-5-5",
            stop_reason=stop_reason,
            stop_details=SimpleNamespace(category="cyber") if stop_reason == "refusal" else None,
            content=[
                SimpleNamespace(type="thinking", thinking=""),
                SimpleNamespace(type="text", text=text),
            ],
            usage=SimpleNamespace(
                input_tokens=2000,
                output_tokens=500,
                cache_read_input_tokens=1000,
                cache_creation_input_tokens=0,
            ),
        )

        def stream(**kwargs):
            self.requests.append(kwargs)
            return FakeStream(message, [text[i : i + 7] for i in range(0, len(text), 7)])

        self.beta = SimpleNamespace(messages=SimpleNamespace(stream=stream))


IMAGE = LLMImage(media_type="image/png", data=b"\x89PNG fake")


def test_request_follows_current_model_rules():
    provider = AnthropicProvider("claude-opus-5-5", client=FakeClient(""))
    req = provider.build_request(
        system="sys",
        prompt="do it",
        images=[IMAGE],
        effort="high",
        max_tokens=1000,
        output_schema={"type": "object"},
    )
    assert "thinking" not in req  # always on for Opus 5.5; explicit settings would 400
    assert "tool_choice" not in req
    assert req["output_config"] == {
        "effort": "high",
        "format": {"type": "json_schema", "schema": {"type": "object"}},
    }
    assert req["betas"] == [FALLBACK_BETA] and req["fallbacks"] == "default"
    content = req["messages"][0]["content"]
    assert content[0]["type"] == "image"
    assert content[0]["cache_control"] == {"type": "ephemeral"}  # stable prefix is cached
    assert content[-1] == {"type": "text", "text": "do it"}
    assert req["messages"][-1]["role"] == "user"  # no assistant prefill


async def test_structured_output_is_validated_and_costed():
    client = FakeClient(sample_analysis().model_dump_json())
    provider = AnthropicProvider("claude-haiku-5-5", client=client)
    analysis, call = await provider.generate_structured(
        step="analyze", system="s", prompt="p", schema=LayoutAnalysis, images=[IMAGE]
    )
    assert analysis.page_type == "pricing page"
    assert call.step == "analyze" and call.model == "claude-haiku-5-5"
    assert call.usage.cache_read_input_tokens == 1000
    assert call.cost_usd == pytest.approx((2000 * 0.10 + 500 * 0.50 + 1000 * 0.01) / 1e6)


async def test_stream_text_forwards_chunks():
    seen: list[str] = []

    async def on_text(chunk: str) -> None:
        seen.append(chunk)

    provider = AnthropicProvider("claude-haiku-5-5", client=FakeClient("hello streaming world"))
    text, _ = await provider.stream_text(step="generate", system="s", prompt="p", on_text=on_text)
    assert text == "hello streaming world"
    assert "".join(seen) == text and len(seen) > 1


@pytest.mark.parametrize(
    ("stop_reason", "error"), [("refusal", LLMRefusalError), ("max_tokens", LLMTruncatedError)]
)
async def test_bad_stop_reasons_raise_with_billed_call(stop_reason, error):
    provider = AnthropicProvider("claude-haiku-5-5", client=FakeClient("x", stop_reason))
    with pytest.raises(error) as exc:
        await provider.stream_text(step="generate", system="s", prompt="p")
    assert exc.value.call is not None and exc.value.call.cost_usd > 0


async def test_invalid_structured_output_raises():
    provider = AnthropicProvider("claude-haiku-5-5", client=FakeClient('{"nope": 1}'))
    with pytest.raises(LLMOutputError):
        await provider.generate_structured(
            step="analyze", system="s", prompt="p", schema=LayoutAnalysis
        )


def test_schema_is_strict():
    """Structured outputs need additionalProperties: false on every object."""
    schema = LayoutAnalysis.model_json_schema()
    objects = [schema, *schema.get("$defs", {}).values()]
    for obj in objects:
        assert obj["additionalProperties"] is False
        assert set(obj["required"]) == set(obj["properties"])


def test_pricing():
    usage = Usage(input_tokens=1_000_000, output_tokens=1_000_000)
    assert cost_usd("claude-opus-5-5", usage) == pytest.approx(24.0)
    assert cost_usd("unknown-model", usage) is None
