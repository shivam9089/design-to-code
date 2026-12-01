from app.core.config import Settings
from app.llm.base import LLMProvider


def get_provider(
    settings: Settings, *, api_key: str | None = None, model: str | None = None
) -> LLMProvider:
    """Resolves the configured provider. `api_key` overrides the server key (BYOK, Phase 8)."""
    model = model or settings.resolved_llm_model

    if settings.llm_provider == "anthropic":
        from app.llm.anthropic_provider import AnthropicProvider

        key = api_key or _secret(settings.anthropic_api_key)
        return AnthropicProvider(model, api_key=key)

    if settings.llm_provider == "gemini":
        from app.llm.gemini_provider import GeminiProvider

        key = api_key or _secret(settings.gemini_api_key)
        fallbacks = [m.strip() for m in settings.gemini_fallback_models.split(",") if m.strip()]
        return GeminiProvider(
            model, api_key=key, tier=settings.gemini_tier, fallback_models=fallbacks
        )

    raise NotImplementedError(
        f"LLM provider '{settings.llm_provider}' is not implemented yet (planned for Phase 9)."
    )


def _secret(value) -> str | None:  # noqa: ANN001 - SecretStr | None
    return value.get_secret_value() if value else None
