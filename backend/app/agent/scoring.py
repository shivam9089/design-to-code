"""How close a render is to the original.

Combined score (PLAN.md §8) = 0.4 × SSIM + 0.2 × pixel match + 0.4 × LLM critique.
The critique arrives with the agent loop (Phase 3); until then, the visual metrics are
re-weighted to fill the whole scale (SSIM 2/3, pixel 1/3).
"""

from pydantic import BaseModel

WEIGHTS = {"ssim": 0.4, "pixel": 0.2, "critique": 0.4}


class Score(BaseModel):
    score: float
    pixel_score: float
    ssim: float
    critique_score: float | None = None
    weights: dict[str, float]


def combined_score(*, ssim: float, pixel_score: float, critique: float | None = None) -> Score:
    parts = {"ssim": ssim, "pixel": pixel_score}
    if critique is not None:
        parts["critique"] = critique
    total_weight = sum(WEIGHTS[k] for k in parts)
    weights = {k: round(WEIGHTS[k] / total_weight, 4) for k in parts}
    value = sum(weights[k] * v for k, v in parts.items())
    return Score(
        score=round(max(0.0, min(1.0, value)), 4),
        pixel_score=pixel_score,
        ssim=ssim,
        critique_score=critique,
        weights=weights,
    )
