"""Measured colors and token mapping (the `extract_tokens` step, PLAN.md §6.2).

The analysis step's colors are a vision model's estimates. Here the dominant colors are measured
from the pixels (exact-color histogram, deterministic), the estimates are snapped to the nearest
measured color, and, when a design system is selected, every color is mapped to its nearest
color token by CIEDE2000 distance. No LLM call.
"""

import io
import math
from dataclasses import asdict, dataclass

from PIL import Image

from app.designsys.colors import RGB, delta_e, parse_color, to_hex, to_lab
from app.designsys.tokens import DesignTokens

PALETTE_SIZE = 12
MIN_SHARE = 0.001  # ignore colors covering less than 0.1% of the image
MERGE_DELTA_E = 1.0  # shades closer than this count as the same color
MAX_SIDE = 800
SNAP_DELTA_E = 6.0  # an estimate this close to a measured color is replaced by it
MATCH_DELTA_E = 5.0  # "same color" for token mapping
# Close enough to suggest the token, with a note. Vision-model color estimates are often ~10 ΔE
# off (e.g. #4b5563 for an actual #44403c), so this is deliberately loose.
NEAR_DELTA_E = 15.0
# …but only between colors of similar colorfulness (Lab chroma), so a cream badge (#fef3c7) is
# not "close" to a neutral grey token just because both are light.
NEAR_MAX_CHROMA_DIFF = 8.0


@dataclass
class Swatch:
    hex: str
    share: float  # fraction of pixels


@dataclass
class ColorMapping:
    hex: str  # the design's color (measured when possible)
    usage: str
    source: str  # "measured" | "estimated"
    token: str | None  # design-system color token, e.g. "brand-600"
    token_hex: str | None
    delta_e: float | None
    match: str  # "exact" (ΔE ≤ 5) | "near" (≤ 15) | "none"


def measure_palette(png: bytes, n: int = PALETTE_SIZE) -> list[Swatch]:
    """Exact-color histogram, then near-duplicates (anti-aliasing, subpixel shades) merged into
    the more common color. Screenshots are mostly flat colors, so this keeps exact values
    (#0d9488) where quantizing would average them into neighbours. Downscaling uses NEAREST so
    no new colors are invented."""
    with Image.open(io.BytesIO(png)) as img:
        rgb = img.convert("RGB")
        if max(rgb.size) > MAX_SIDE:
            scale = MAX_SIDE / max(rgb.size)
            rgb = rgb.resize(
                (max(1, round(rgb.width * scale)), max(1, round(rgb.height * scale))),
                Image.Resampling.NEAREST,
            )
        counts = rgb.getcolors(maxcolors=rgb.width * rgb.height) or []
    total = rgb.width * rgb.height
    merged: list[list] = []  # [rgb, count]
    for count, color in sorted(counts, key=lambda c: -c[0]):
        if count / total < MIN_SHARE / 4:
            break
        for entry in merged:
            if delta_e(color, entry[0]) < MERGE_DELTA_E:
                entry[1] += count
                break
        else:
            merged.append([color, count])
    swatches = [Swatch(to_hex(c), round(k / total, 4)) for c, k in merged if k / total >= MIN_SHARE]
    return sorted(swatches, key=lambda s: -s.share)[:n]


def nearest(rgb: RGB, candidates: dict[str, RGB]) -> tuple[str, float] | None:
    best: tuple[str, float] | None = None
    for name, c in candidates.items():
        d = delta_e(rgb, c)
        if best is None or d < best[1]:
            best = (name, d)
    return best


def _chroma_diff(a: RGB, b: RGB) -> float:
    _, a1, b1 = to_lab(a)
    _, a2, b2 = to_lab(b)
    return abs(math.hypot(a1, b1) - math.hypot(a2, b2))


def map_colors(
    analysis_colors: list[dict[str, str]],
    palette: list[Swatch],
    tokens: DesignTokens | None,
) -> list[ColorMapping]:
    """One row per estimated color (snapped to the measured palette), then measured colors the
    analysis did not mention that cover at least 2% of the image."""
    measured = {s.hex: parse_color(s.hex) for s in palette}
    measured_rgb = {h: rgb for h, rgb in measured.items() if rgb}
    token_rgb = tokens.color_rgb() if tokens else {}

    rows: list[ColorMapping] = []
    seen: set[str] = set()
    sources: list[tuple[str, str]] = [(c["hex"], c.get("usage", "")) for c in analysis_colors]
    sources += [
        (s.hex, f"{round(s.share * 100)}% of the image") for s in palette if s.share >= 0.02
    ]
    for i, (value, usage) in enumerate(sources):
        rgb = parse_color(value)
        if rgb is None:
            continue
        source = "estimated" if i < len(analysis_colors) else "measured"
        if source == "estimated":
            snap = nearest(rgb, measured_rgb)
            if snap and snap[1] <= SNAP_DELTA_E:
                rgb, source = measured_rgb[snap[0]], "measured"
        hex_ = to_hex(rgb)
        if hex_ in seen:
            continue
        seen.add(hex_)
        token = nearest(rgb, token_rgb) if token_rgb else None
        if token is None:
            rows.append(ColorMapping(hex_, usage, source, None, None, None, "none"))
            continue
        name, d = token
        if d <= MATCH_DELTA_E:
            match = "exact"
        elif d <= NEAR_DELTA_E and _chroma_diff(rgb, token_rgb[name]) <= NEAR_MAX_CHROMA_DIFF:
            match = "near"
        else:
            match = "none"
        rows.append(
            ColorMapping(hex_, usage, source, name, to_hex(token_rgb[name]), round(d, 2), match)
        )
    return rows


def tokens_context(
    palette: list[Swatch],
    mapping: list[ColorMapping],
    tokens: DesignTokens | None,
) -> str:
    """The prompt section for colors (and the design system, when one is selected)."""
    lines: list[str] = []
    if tokens is None:
        lines.append(
            "Colors measured from the screenshot's pixels (exact, prefer them over estimates): "
            + ", ".join(f"{s.hex} ({round(s.share * 100)}%)" for s in palette)
        )
        return "\n".join(lines)

    lines += [
        f'## Design system: "{tokens.name}"',
        "The page must be built with this design system. Its tokens are installed in the "
        "Tailwind theme of the sandbox, so use them as classes (bg-brand-600, text-ink-900, "
        "rounded-card) instead of arbitrary values like bg-[#0d9488]. Use an arbitrary value only "
        'for a color marked "no token".',
        "",
        tokens.prompt_summary(),
        "",
        "Colors in the screenshot mapped to the nearest token (CIEDE2000 distance; under 5 "
        "looks identical):",
    ]
    for m in mapping:
        if m.match == "none" or m.token is None:
            lines.append(f"- {m.hex} ({m.usage}): no token, use [{m.hex}]")
        else:
            note = "" if m.match == "exact" else " (close, not identical)"
            lines.append(f"- {m.hex} ({m.usage}) → {m.token} ({m.token_hex}, ΔE {m.delta_e}){note}")
    return "\n".join(lines)


def as_dicts(items: list) -> list[dict]:  # noqa: ANN001 - dataclass instances
    return [asdict(i) for i in items]
