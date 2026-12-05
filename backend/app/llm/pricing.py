"""Per-model prices in USD per 1M tokens.

Cache writes use the 5-minute TTL rate (1.25x input). Values marked "assumed" follow the
usual 0.1x-input cache-read ratio; check the pricing page and update them when they change.
"""

from dataclasses import dataclass

from app.llm.base import Usage


@dataclass(frozen=True)
class ModelPrice:
    input: float
    output: float
    cache_read: float
    cache_write: float


PRICES: dict[str, ModelPrice] = {
    "claude-opus-5-5": ModelPrice(input=4.00, output=20.00, cache_read=0.20, cache_write=5.00),
    "claude-sonnet-5-5": ModelPrice(input=2.00, output=10.00, cache_read=0.10, cache_write=2.50),
    # Prompts up to 100K tokens (higher rates above that). Cache read assumed.
    "claude-haiku-5-5": ModelPrice(input=0.10, output=0.50, cache_read=0.01, cache_write=0.125),
    # Possible server-side fallback targets. Cache reads assumed.
    "claude-opus-5": ModelPrice(input=5.00, output=25.00, cache_read=0.50, cache_write=6.25),
    "claude-opus-4-8": ModelPrice(input=5.00, output=25.00, cache_read=0.50, cache_write=6.25),
    "claude-sonnet-5": ModelPrice(input=2.00, output=10.00, cache_read=0.20, cache_write=2.50),
    # Gemini PAID tier (the free tier costs $0; see GeminiProvider). 3.8 Flash uses the prices
    # that start on 2027-01-01 (until then they are half), so budget caps stay conservative.
    # Gemini caching is implicit (no write premium), so cache_write equals input.
    "gemini-3.8-flash": ModelPrice(input=1.50, output=7.50, cache_read=0.15, cache_write=1.50),
    "gemini-3.5-flash-lite": ModelPrice(input=0.30, output=2.50, cache_read=0.03, cache_write=0.30),
    # OpenAI, standard tier, prompts up to 272K tokens (developers.openai.com/api/docs/pricing,
    # 2026-12-05). Caching is automatic (no write premium), so cache_write equals input.
    "gpt-6.2-astra": ModelPrice(input=8.00, output=40.00, cache_read=0.40, cache_write=8.00),
    "gpt-6.2-sol": ModelPrice(input=2.00, output=10.00, cache_read=0.10, cache_write=2.00),
    "gpt-6.1-terra": ModelPrice(input=1.00, output=5.00, cache_read=0.05, cache_write=1.00),
    "gpt-6-luna": ModelPrice(input=0.10, output=0.50, cache_read=0.01, cache_write=0.10),
}


def cost_usd(model: str, usage: Usage) -> float | None:
    price = PRICES.get(model)
    if price is None:
        return None
    total = (
        usage.input_tokens * price.input
        + usage.output_tokens * price.output
        + usage.cache_read_input_tokens * price.cache_read
        + usage.cache_creation_input_tokens * price.cache_write
    )
    return round(total / 1_000_000, 6)
