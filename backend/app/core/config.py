from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """App settings, read from environment variables or the repo-root `.env` file."""

    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"), env_file_encoding="utf-8", extra="ignore"
    )

    # LLM
    llm_provider: Literal["anthropic", "gemini", "openai", "ollama"] = "anthropic"
    llm_model: str | None = None  # None → the provider's default (DEFAULT_MODELS)
    anthropic_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    # "free": Gemini free tier (no cost; Google may use content to improve its products).
    gemini_tier: Literal["free", "paid"] = "free"
    # Tried in order when the main Gemini model is overloaded or rate-limited (comma-separated).
    gemini_fallback_models: str = "gemini-3.5-flash-lite"
    # Waits (20 s, 40 s, …) when every Gemini model is busy. Benchmarks can afford more.
    gemini_busy_retries: int = 1
    openai_api_key: SecretStr | None = None

    # App mode (PLAN.md §16). "replay": no live runs on the server key; visitors watch recorded
    # runs (data/recordings/), or run live with their own key when BYOK is on.
    app_mode: Literal["live", "replay"] = "live"
    byok_enabled: bool = False
    replay_speed: float = 2.0  # recorded time / replay time
    replay_max_gap_s: float = 1.5  # longest pause between replayed events (skips slow waits)
    replay_retention_hours: int = 24  # replay runs are deleted after this
    # Abuse limits per client IP (live runs: server key or BYOK; replays are cheap but not free).
    runs_per_hour_per_ip: int = 10
    replays_per_hour_per_ip: int = 60
    max_concurrent_runs: int = 3  # live runs at once, across all visitors
    max_run_cost_usd: float = 1.50
    # Global cap on billed spend per UTC day (server key): new runs and evals stop past it.
    max_daily_cost_usd: float = 5.00

    # Agent loop (PLAN.md §6.3)
    max_iterations: int = 4  # renders scored per run, including the first version
    target_score: float = 0.90  # stop once the combined score reaches this
    max_run_seconds: int = 900
    # LangGraph checkpoints: "auto" uses Postgres when DATABASE_URL is reachable, else memory.
    checkpointer: Literal["auto", "postgres", "memory"] = "auto"

    # RAG (PLAN.md §8). "auto" retrieves when the knowledge base is ingested in Postgres.
    rag: Literal["auto", "on", "off"] = "auto"
    embed_model: str = "BAAI/bge-small-en-v1.5"  # 384-dim, ~70 MB, runs on CPU (ONNX)
    rerank_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"  # cross-encoder, ~80 MB
    rag_context_chars: int = 24_000  # budget for retrieved docs in a prompt (~6k tokens)
    # Design systems (Phase 5): uploaded tokens.json + components, stored in Postgres.
    design_systems: bool = True
    # Saved runs as few-shot examples: CLIP image + text similarity (PLAN.md §8.1).
    examples: Literal["auto", "off"] = "auto"
    image_embed_model: str = "Qdrant/clip-ViT-B-32-vision"  # 512-dim, ~340 MB, CPU (ONNX)
    example_min_score: float = 0.85  # only examples whose final score reached this
    # 0.7 × image cosine + 0.3 × text cosine. CLIP on UI screenshots: same layout with other colors
    # or text 0.975–0.985, different page types 0.58–0.79 (PROGRESS.md, Phase 5 calibration).
    example_min_similarity: float = 0.85
    max_examples: int = 2

    # Langfuse traces (PLAN.md §14). Off unless both keys are set. Self-hosted: infra/langfuse.
    langfuse_public_key: str | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_host: str = "http://localhost:3000"  # as the backend reaches it
    langfuse_public_url: str | None = None  # as the browser reaches it (default: langfuse_host)
    langfuse_project_id: str = "d2c-agent"  # for trace links (infra/langfuse sets this id)
    langfuse_environment: str = "development"
    # Send prompt and output text (never images or keys). Off by default.
    langfuse_capture_content: bool = False

    # Services
    database_url: str = "postgresql://d2c:d2c@localhost:5432/d2c"
    renderer_url: str = "http://localhost:4001"
    renderer_timeout_s: float = 60.0
    cors_origins: str = "http://localhost:5173"

    # Storage (runs, recordings). Relative paths resolve from the backend/ folder.
    data_dir: Path = Path("../data")

    @property
    def models_dir(self) -> Path:
        return self.data_dir / "models"

    @property
    def kb_dir(self) -> Path:
        return self.data_dir / "kb"

    @property
    def recordings_dir(self) -> Path:
        return self.data_dir / "recordings"

    @property
    def design_systems_dir(self) -> Path:
        """Bundled sample design systems (`<name>/tokens.json` + `components/*.tsx`)."""
        return self.data_dir / "design-systems"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def resolved_llm_model(self) -> str:
        return self.llm_model or DEFAULT_MODELS.get(self.llm_provider, "")

    @property
    def server_key_configured(self) -> bool:
        return self.key_configured(self.llm_provider)

    def key_configured(self, provider: str) -> bool:
        """Whether the server has its own key for `provider` (never the key itself)."""
        key = {
            "anthropic": self.anthropic_api_key,
            "gemini": self.gemini_api_key,
            "openai": self.openai_api_key,
        }.get(provider)
        return bool(key and key.get_secret_value())


DEFAULT_MODELS = {
    "anthropic": "claude-opus-5-5",
    "gemini": "gemini-3.8-flash",  # most capable Flash model on the Gemini free tier
    "openai": "gpt-6.2-sol",  # OpenAI's balanced GPT-6 model, priced like Sonnet 5.5
}


@lru_cache
def get_settings() -> Settings:
    return Settings()
