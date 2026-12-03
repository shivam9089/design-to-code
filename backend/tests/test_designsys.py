"""Design systems without a database: colors, token parsing, theme CSS, measured palette and
token mapping, component checks, and token adherence of generated code."""

import io
import json
from pathlib import Path

import pytest
from PIL import Image

from app.designsys import components
from app.designsys.adherence import color_usage
from app.designsys.colors import delta_e, parse_color
from app.designsys.palette import map_colors, measure_palette, tokens_context
from app.designsys.tokens import TokenError, parse_tokens

ACME = Path(__file__).resolve().parents[2] / "data" / "design-systems" / "acme"


def acme_tokens():
    return parse_tokens(json.loads((ACME / "tokens.json").read_text()))


def acme_files() -> dict[str, str]:
    return {p.name: p.read_text() for p in sorted((ACME / "components").glob("*.tsx"))}


# --- colors --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "rgb"),
    [
        ("#0d9488", (13, 148, 136)),
        ("#FFF", (255, 255, 255)),
        ("#0d948880", (13, 148, 136)),
        ("rgb(13 148 136 / 0.5)", (13, 148, 136)),
        ("rgba(13, 148, 136, 1)", (13, 148, 136)),
        ("hsl(0 100% 50%)", (255, 0, 0)),
        ("oklch(1 0 0)", (255, 255, 255)),
        ("oklch(0.205 0 0)", (23, 23, 23)),  # shadcn's neutral primary (#171717)
        ("oklch(0.6 0.118 184.704)", (0, 150, 137)),  # Tailwind teal-600 ≈ #009689
    ],
)
def test_parse_color(value, rgb):
    assert parse_color(value) == rgb


@pytest.mark.parametrize("value", ["teal", "#12", "rgb(1,2)", "url(x)", "oklch(a b c)", ""])
def test_parse_color_rejects_other_values(value):
    assert parse_color(value) is None


def test_delta_e():
    assert delta_e((13, 148, 136), (13, 148, 136)) == 0
    assert delta_e((0, 0, 0), (255, 255, 255)) == pytest.approx(100, abs=0.1)
    assert delta_e((13, 148, 136), (15, 150, 137)) < 1.5  # barely visible
    assert delta_e((13, 148, 136), (245, 158, 11)) > 40  # teal vs amber
    # Symmetric.
    assert delta_e((200, 30, 40), (30, 40, 200)) == pytest.approx(
        delta_e((30, 40, 200), (200, 30, 40))
    )


# --- tokens --------------------------------------------------------------------------------


def test_acme_tokens_parse_and_resolve_references():
    t = acme_tokens()
    assert t.name == "Acme"
    assert t.color["brand-600"] == "#0d9488"
    assert t.color["accent"] == "#f59e0b"  # W3C {"$value": …} leaf
    assert t.semantic["primary"] == "#0d9488" and t.semantic_refs["primary"] == "brand-600"
    assert t.semantic["primary-foreground"] == "#ffffff"
    assert t.semantic["radius"] == "0.75rem"
    assert t.radius == {"card": "16px", "pill": "9999px"}


def test_theme_css_defines_utilities_and_overrides_shadcn_variables():
    css = acme_tokens().theme_css()
    assert "@theme {" in css and "  --color-brand-600: #0d9488;" in css
    assert "  --radius-card: 16px;" in css and "  --text-display: 44px;" in css
    assert ":root {" in css and "  --primary: #0d9488;" in css
    # Nothing the renderer would refuse.
    assert "<" not in css and "url(" not in css and "@import" not in css


def test_prompt_summary_lists_token_classes():
    summary = acme_tokens().prompt_summary()
    assert "- brand: 50 #f0fdfa" in summary
    assert "primary = brand-600" in summary
    assert "rounded-card = 16px" in summary


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ([], "JSON object"),
        ({"colour": {}}, "Unknown top-level keys: colour"),
        ({"color": {"brand color": "#fff"}}, "lowercase"),
        ({"color": {"brand": "#ff"}}, "Invalid color"),
        ({"color": {"x": "red; } body { display: none"}}, "Invalid color"),
        ({"radius": {"card": "16px; color: red"}}, "Invalid radius"),
        ({"font": {"sans": "Inter</style>"}}, "Invalid font"),
        ({"shadow": {"x": "0 0 1px url(http://x)"}}, "Invalid shadow"),
        ({"semantic": {"sidebar": "#fff"}}, "Unknown semantic key"),
        ({"semantic": {"primary": "brand.600"}}, "Invalid color"),  # unknown reference
        ({"name": "Empty"}, "no tokens"),
    ],
)
def test_invalid_tokens_are_rejected(data, message):
    with pytest.raises(TokenError, match=message):
        parse_tokens(data)


# --- palette and mapping -------------------------------------------------------------------


def png(regions: list[tuple[tuple[int, int, int], float]], size=(200, 100)) -> bytes:
    """Vertical stripes: (color, share of the width)."""
    img = Image.new("RGB", size, regions[0][0])
    x = 0
    for color, share in regions:
        w = round(size[0] * share)
        img.paste(color, (x, 0, x + w, size[1]))
        x += w
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_measure_palette_finds_the_dominant_colors():
    palette = measure_palette(
        png([((255, 255, 255), 0.7), ((13, 148, 136), 0.25), ((28, 25, 23), 0.05)])
    )
    assert [s.hex for s in palette] == ["#ffffff", "#0d9488", "#1c1917"]
    assert palette[0].share == pytest.approx(0.7, abs=0.01)


def test_map_colors_snaps_estimates_and_maps_to_tokens():
    palette = measure_palette(png([((255, 255, 255), 0.7), ((13, 148, 136), 0.3)]))
    tokens = acme_tokens()
    rows = map_colors(
        [
            {"hex": "#109a8c", "usage": "primary button"},  # estimate, close to measured teal
            {"hex": "#7c3aed", "usage": "badge"},  # violet: no token near it
            {"hex": "#4b5563", "usage": "body text"},  # estimate ~12.7 ΔE from ink-700
            {"hex": "#fef3c7", "usage": "trial badge"},  # cream: light like sand-100, not neutral
        ],
        palette,
        tokens,
    )
    by_usage = {r.usage: r for r in rows}
    button = by_usage["primary button"]
    assert button.hex == "#0d9488" and button.source == "measured"
    assert button.token == "brand-600" and button.match == "exact" and button.delta_e < 1
    assert by_usage["badge"].match == "none"
    assert by_usage["body text"].token == "ink-700" and by_usage["body text"].match == "near"
    assert by_usage["trial badge"].match == "none"
    white = next(r for r in rows if r.hex == "#ffffff")  # measured, not in the analysis
    assert white.token == "surface" and white.match == "exact"

    text = tokens_context(palette, rows, tokens)
    assert '## Design system: "Acme"' in text
    assert "#0d9488 (primary button) → brand-600" in text
    assert "#7c3aed (badge): no token, use [#7c3aed]" in text


def test_tokens_context_without_a_design_system_lists_measured_colors():
    palette = measure_palette(png([((255, 255, 255), 0.6), ((13, 148, 136), 0.4)]))
    text = tokens_context(palette, map_colors([], palette, None), None)
    assert text.startswith("Colors measured from the screenshot's pixels")
    assert "#ffffff (60%)" in text and "Design system" not in text


# --- components ----------------------------------------------------------------------------


def test_acme_components_pass_the_checks_and_become_chunks():
    files = acme_files()
    components.check_files(files)
    assert components.exports(files["PlanCard.tsx"]) == ["PlanCard"]
    usage = components.usage("PlanCard.tsx", files["PlanCard.tsx"])
    assert 'import { PlanCard } from "./ds/PlanCard"' in usage
    assert "Pricing plan card" in usage and "highlighted?: boolean" in usage
    assert components.mounted(files)["ds/Pill.tsx"] == files["Pill.tsx"]

    chunks = components.chunks("abc123def456", acme_tokens(), files)
    ids = {c.id for c in chunks}
    assert "ds:abc123def456/PlanCard#usage" in ids and "ds:abc123def456/PlanCard#source" in ids
    assert "ds:abc123def456/tokens#color" in ids
    assert all(c.library == "ds:abc123def456" for c in chunks)


@pytest.mark.parametrize(
    ("files", "message"),
    [
        ({"../evil.tsx": "export function A() {}"}, "simple name"),
        ({"styles.css": "a{}"}, ".tsx or .ts"),
        ({"A.tsx": 'import x from "left-pad"\nexport function A() {}'}, "imports 'left-pad'"),
        ({"A.tsx": 'import x from "../secrets"\nexport function A() {}'}, "imports '../secrets'"),
        ({"A.tsx": "const a = 1"}, "no exported component"),
    ],
)
def test_component_checks(files, message):
    with pytest.raises(components.ComponentError, match=message):
        components.check_files(files)


# --- adherence -----------------------------------------------------------------------------


def test_color_usage_classifies_color_utilities():
    code = """
      <div className="bg-brand-600 text-white hover:bg-brand-700 border-sand-200/50 p-4 text-sm">
        <span className="text-ink-900 bg-[#0d9488] text-muted-foreground border-b ring-2" />
        <Button className="bg-primary text-slate-500 rounded-card" />
      </div>"""
    usage = color_usage(code, acme_tokens())
    assert usage["token"] == 4  # brand-600, brand-700, sand-200/50, ink-900
    assert usage["theme"] == 2  # muted-foreground, primary
    assert usage["arbitrary"] == 1 and usage["palette"] == 2  # [#0d9488]; white, slate-500
    assert usage["adherence"] == pytest.approx(6 / 9, abs=0.001)
    assert set(usage["off_system"]) == {"[#0d9488]", "white", "slate-500"}
