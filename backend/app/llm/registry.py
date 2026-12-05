from app.core.config import DEFAULT_MODELS, Settings
from app.llm.base import LLMProvider

# Models a visitor may pick with their own key (BYOK, PLAN.md §7.5); the first is the default.
# Every one has a price in pricing.py, so the per-run cost cap protects the visitor too.
BYOK_MODELS: dict[str, tuple[str, ...]] = {
    "anthropic": ("claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"),
    "gemini": ("gemini-3.8-flash", "gemini-3.5-flash-lite"),
    "openai": ("gpt-6.2-sol", "gpt-6.2-astra", "gpt-6.1-terra", "gpt-6-luna"),
}


def get_provider(
    settings: Settings,
    *,
    api_key: str | None = None,
    model: str | None = None,
    provider: str | None = None,
) -> LLMProvider:
    """Resolves the configured provider. `api_key` (+ `provider`, `model`) is a visitor's key
    (BYOK): it lives only in the returned object, never in settings, logs or storage."""
    name = provider or settings.llm_provider
    byok = api_key is not None
    if model is None:
        if byok and name in BYOK_MODELS:
            model = BYOK_MODELS[name][0]
        elif name != settings.llm_provider:  # another provider on the server's keys (evals)
            model = DEFAULT_MODELS.get(name, "")
        else:
            model = settings.resolved_llm_model

    if name == "anthropic":
        from app.llm.anthropic_provider import AnthropicProvider

        key = api_key or _secret(settings.anthropic_api_key)
        return AnthropicProvider(model, api_key=key)

    if name == "gemini":
        from app.llm.gemini_provider import GeminiProvider

        if byok:
            # A visitor's key: no fallback to models they didn't pick, and costs estimated at the
            # paid price (we can't tell their tier), so the per-run cost cap applies.
            return GeminiProvider(model, api_key=api_key, tier="paid")
        key = _secret(settings.gemini_api_key)
        fallbacks = [m.strip() for m in settings.gemini_fallback_models.split(",") if m.strip()]
        return GeminiProvider(
            model,
            api_key=key,
            tier=settings.gemini_tier,
            fallback_models=fallbacks,
            busy_retries=settings.gemini_busy_retries,
        )

    if name == "openai":
        from app.llm.openai_provider import OpenAIProvider

        return OpenAIProvider(model, api_key=api_key or _secret(settings.openai_api_key))

    raise NotImplementedError(f"LLM provider '{name}' is not implemented.")


def _secret(value) -> str | None:  # noqa: ANN001 - SecretStr | None
    return value.get_secret_value() if value else None
