"""How well generated code sticks to a design system: every color utility in the code is
classified as a design-system token, a theme variable (shadcn/ui semantic colors, which the
design system overrides), an arbitrary value (`bg-[#0d9488]`) or a stock Tailwind palette color
(`bg-teal-600`). Adherence = (token + theme) / all color utilities."""

import re

from app.designsys.tokens import SEMANTIC_KEYS, DesignTokens

COLOR_UTIL_RE = re.compile(
    r"(?<![\w-])(?:[a-z-]+:)*(?:bg|text|border(?:-[trblxy])?|ring|fill|stroke|from|via|to|"
    r"outline|divide|accent|caret|decoration|placeholder)-(\[[^\]\s]+\]|[a-z]+(?:-[a-z0-9]+)*)"
    r"(?:/[0-9]+)?(?![\w-])"
)
PALETTE = (
    "slate gray zinc neutral stone red orange amber yellow lime green emerald teal cyan sky "
    "blue indigo violet purple fuchsia pink rose"
).split()
PALETTE_RE = re.compile(rf"^(?:{'|'.join(PALETTE)})-\d{{2,3}}$|^(?:white|black)$")
ARBITRARY_COLOR_RE = re.compile(r"^\[(?:#|rgb|hsl|oklch|color)", re.I)
THEME = set(SEMANTIC_KEYS) - {"radius"}


def color_usage(code: str, tokens: DesignTokens | None) -> dict[str, object]:
    token_names = set(tokens.color) if tokens else set()
    counts = {"token": 0, "theme": 0, "arbitrary": 0, "palette": 0}
    off_system: dict[str, int] = {}
    for value in COLOR_UTIL_RE.findall(code):
        if value in token_names:
            counts["token"] += 1
        elif value in THEME:
            counts["theme"] += 1
        elif ARBITRARY_COLOR_RE.match(value):
            counts["arbitrary"] += 1
            off_system[value] = off_system.get(value, 0) + 1
        elif PALETTE_RE.match(value):
            counts["palette"] += 1
            off_system[value] = off_system.get(value, 0) + 1
        # anything else is not a color (text-sm, border-2, ring-offset-2, …)
    total = sum(counts.values())
    return {
        **counts,
        "total": total,
        "adherence": round((counts["token"] + counts["theme"]) / total, 3) if total else None,
        "off_system": sorted(off_system, key=lambda v: -off_system[v])[:8],
    }
