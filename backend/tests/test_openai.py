"""OpenAI adapter (Responses API) against a fake client: request shape, streaming, structured
output, refusals, truncation, error mapping, key checks, registry and eval wiring."""

from types import SimpleNamespace

import httpx2
import openai
import pytest
from pydantic import SecretStr

from app.agent.schemas import Critique
from app.core.config import Settings
from app.evals.benchmark import Variant
from app.llm.base import (
    LLMAuthError,
    LLMImage,
    LLMRateLimitError,
    LLMRefusalError,
    LLMTruncatedError,
    LLMUnavailableError,
)
from app.llm.openai_provider import OpenAIProvider
from app.llm.registry import BYOK_MODELS, get_provider

IMAGE = LLMImage(media_type="image/png", data=b"\x89PNG fake")


def usage(inp=1000, cached=600, out=300):
    return SimpleNamespace(
        input_tokens=inp,
        input_tokens_details=SimpleNamespace(cached_tokens=cached),
        output_tokens=out,
    )


def response(text="", *, status="completed", parsed=None, output=None, reason=None):
    return SimpleNamespace(
        id="resp_1",
        model="gpt-6.2-sol",
        status=status,
        usage=usage(),
        output=output
        or [SimpleNamespace(type="message", content=[SimpleNamespace(type="output_text")])],
        output_text=text,
        output_parsed=parsed,
        incomplete_details=SimpleNamespace(reason=reason) if reason else None,
    )


def delta(text):
    return SimpleNamespace(type="response.output_text.delta", delta=text)


class FakeStream:
    def __init__(self, events, final, error=None):
        self.events, self.final, self.error = events, final, error

    async def __aenter__(self):
        if self.error:
            raise self.error
        return self

    async def __aexit__(self, *exc):
        return False

    def __aiter__(self):
        async def gen():
            for e in self.events:
                yield e

        return gen()

    async def get_final_response(self):
        return self.final


class FakeClient:
    def __init__(self, events=(), final=None, error=None, retrieve_error=None):
        self.requests: list[dict] = []

        def stream(**kwargs):
            self.requests.append(kwargs)
            return FakeStream(list(events), final or response(), error)

        async def retrieve(model, **_):
            if retrieve_error:
                raise retrieve_error
            return SimpleNamespace(id=model)

        self.responses = SimpleNamespace(stream=stream)
        self.models = SimpleNamespace(retrieve=retrieve)


def api_error(cls, status, code=None):
    request = httpx2.Request("POST", "https://api.openai.com/v1/responses")
    body = {"error": {"message": "nope", "code": code}}
    return cls(
        "nope", response=httpx2.Response(status, request=request, json=body), body=body["error"]
    )


async def test_streams_code_with_the_screenshot_and_effort():
    client = FakeClient([delta("export "), delta("default App")], response("export default App"))
    provider = OpenAIProvider("gpt-6.2-sol", client=client)
    chunks: list[str] = []

    async def on_text(t):
        chunks.append(t)

    text, call = await provider.stream_text(
        step="generate",
        system="sys",
        prompt="build it",
        images=[IMAGE],
        effort="xhigh",
        on_text=on_text,
    )
    assert text == "export default App" and chunks == ["export ", "default App"]
    req = client.requests[0]
    assert req["instructions"] == "sys" and req["reasoning"] == {"effort": "xhigh"}
    assert req["store"] is False and "text_format" not in req
    parts = req["input"][0]["content"]
    assert parts[0]["type"] == "input_image" and parts[0]["image_url"].startswith(
        "data:image/png;base64,"
    )
    assert parts[1] == {"type": "input_text", "text": "build it"}
    # 1000 input incl. 600 cached; $2 / $0.10 / $10 per 1M.
    assert call.usage.input_tokens == 400 and call.usage.cache_read_input_tokens == 600
    assert call.cost_usd == pytest.approx((400 * 2 + 600 * 0.1 + 300 * 10) / 1e6)
    assert call.provider == "openai" and call.request_id == "resp_1"


async def test_structured_output_is_parsed_by_the_sdk():
    critique = Critique(similarity=0.9, summary="close", issues=[])
    client = FakeClient(final=response(parsed=critique))
    provider = OpenAIProvider("gpt-6.2-sol", client=client)
    result, _ = await provider.generate_structured(
        step="critique", system="s", prompt="p", schema=Critique
    )
    assert result == critique and client.requests[0]["text_format"] is Critique


async def test_refusal_truncation_and_filter():
    refusal = [
        SimpleNamespace(type="message", content=[SimpleNamespace(type="refusal", refusal="no")])
    ]
    cases = [
        (response(output=refusal), LLMRefusalError),
        (response(status="incomplete", reason="max_output_tokens"), LLMTruncatedError),
        (response(status="incomplete", reason="content_filter"), LLMRefusalError),
    ]
    for final, error in cases:
        provider = OpenAIProvider("gpt-6.2-sol", client=FakeClient(final=final))
        with pytest.raises(error) as info:
            await provider.stream_text(step="generate", system="s", prompt="p")
        assert info.value.call is not None  # billed, so the cost is still recorded


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (api_error(openai.RateLimitError, 429), LLMRateLimitError),
        (api_error(openai.RateLimitError, 429, "insufficient_quota"), LLMAuthError),
        (api_error(openai.InternalServerError, 503), LLMUnavailableError),
        (api_error(openai.AuthenticationError, 401), LLMAuthError),
    ],
)
async def test_errors_are_mapped(error, expected):
    provider = OpenAIProvider("gpt-6.2-sol", client=FakeClient(error=error))
    with pytest.raises(expected):
        await provider.stream_text(step="generate", system="s", prompt="p")


async def test_check_key():
    await OpenAIProvider("gpt-6.2-sol", client=FakeClient()).check_key()
    bad = OpenAIProvider(
        "gpt-6.2-sol", client=FakeClient(retrieve_error=api_error(openai.AuthenticationError, 401))
    )
    with pytest.raises(LLMAuthError, match="rejected"):
        await bad.check_key()


def test_registry_and_byok_models(tmp_path):
    settings = Settings(
        _env_file=None,
        llm_provider="openai",
        openai_api_key=SecretStr("sk-test"),
        data_dir=tmp_path,
    )
    provider = get_provider(settings)
    assert provider.name == "openai" and provider.model == "gpt-6.2-sol"
    assert settings.server_key_configured
    assert BYOK_MODELS["openai"][0] == "gpt-6.2-sol"
    visitor = get_provider(settings, api_key="sk-visitor", provider="openai", model="gpt-6-luna")
    assert visitor.model == "gpt-6-luna"
    # Another provider on the server's keys (eval variants) gets that provider's default model.
    other = Settings(
        _env_file=None,
        llm_provider="gemini",
        gemini_api_key=SecretStr("x"),
        openai_api_key=SecretStr("sk-test"),
        data_dir=tmp_path,
    )
    assert get_provider(other, provider="openai").model == "gpt-6.2-sol"
    assert other.key_configured("openai") and not other.key_configured("anthropic")


def test_variants_can_switch_provider():
    v = Variant(name="gpt", provider="openai", model="gpt-6.1-terra")
    assert v.provider == "openai"
    with pytest.raises(ValueError):
        Variant(name="x", provider="ollama")
