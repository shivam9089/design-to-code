from app.core.config import Settings
from app.llm.anthropic_provider import AnthropicProvider
from app.llm.base import LLMProvider


def get_provider(
    settings: Settings, *, api_key: str | None = None, model: str | None = None
) -> LLMProvider:
    """Resolves the configured provider. `api_key` overrides the server key (BYOK, Phase 8)."""
    if settings.llm_provider == "anthropic":
        key = api_key or (
            settings.anthropic_api_key.get_secret_value() if settings.anthropic_api_key else None
        )
        return AnthropicProvider(model or settings.llm_model, api_key=key)
    raise NotImplementedError(
        f"LLM provider '{settings.llm_provider}' is not implemented yet (planned for Phase 9)."
    )
