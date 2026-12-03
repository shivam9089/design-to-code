"""Design tokens: parsing an uploaded `tokens.json`, validating every value, and turning the
tokens into Tailwind v4 theme CSS for the render service.

Accepted format (documented in data/design-systems/README.md). Leaves are plain strings or
W3C design-token objects (`{"$value": "#0d9488", "$type": "color"}`):

    {
      "name": "Acme",
      "color":    {"brand": {"50": "#f0fdfa", "600": "#0d9488"}, "surface": "#ffffff"},
      "semantic": {"primary": "brand.600", "background": "{color.surface}", "radius": "0.5rem"},
      "font":     {"sans": "Inter, ui-sans-serif, system-ui, sans-serif"},
      "radius":   {"card": "12px"},
      "text":     {"display": "48px"},
      "shadow":   {"card": "0 1px 2px rgb(0 0 0 / 0.06)"}
    }

- `color.brand.600` becomes `--color-brand-600`, so the generated code can use `bg-brand-600`.
- `semantic` overrides the shadcn/ui theme variables (`--primary`, `--radius`, …), so the
  vendored components take on the design system's look without code changes.
- Values are checked strictly (colors must parse, lengths are px/rem/em, fonts and shadows use
  a small character set), because they end up in CSS inside the render sandbox.
"""

import re
from dataclasses import dataclass, field
from typing import Any

from app.designsys.colors import RGB, parse_color, to_hex

GROUPS = ("color", "font", "radius", "text", "shadow")
THEME_PREFIX = {
    "color": "color",
    "font": "font",
    "radius": "radius",
    "text": "text",
    "shadow": "shadow",
}
# shadcn/ui theme variables a design system may override (renderer/ui/theme.css).
SEMANTIC_KEYS = (
    "background foreground card card-foreground popover popover-foreground primary "
    "primary-foreground secondary secondary-foreground muted muted-foreground accent "
    "accent-foreground destructive border input ring radius"
).split()
MAX_TOKENS = 400
NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
LENGTH_RE = re.compile(r"^\d+(\.\d+)?(px|rem|em)$|^0$")
FONT_RE = re.compile(r"^[A-Za-z0-9 ,\"'-]{1,200}$")
SHADOW_RE = re.compile(r"^[a-z0-9 #.,%()/-]{1,200}$")


class TokenError(ValueError):
    pass


@dataclass
class DesignTokens:
    name: str
    color: dict[str, str] = field(default_factory=dict)  # "brand-600" → "#0d9488"
    font: dict[str, str] = field(default_factory=dict)
    radius: dict[str, str] = field(default_factory=dict)
    text: dict[str, str] = field(default_factory=dict)
    shadow: dict[str, str] = field(default_factory=dict)
    semantic: dict[str, str] = field(default_factory=dict)  # "primary" → resolved CSS value
    semantic_refs: dict[str, str] = field(default_factory=dict)  # "primary" → "brand-600"

    def to_json(self) -> dict[str, Any]:
        return {
            "name": self.name,
            **{g: getattr(self, g) for g in GROUPS},
            "semantic": self.semantic,
            "semantic_refs": self.semantic_refs,
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> "DesignTokens":
        return cls(
            name=data["name"],
            **{g: dict(data.get(g, {})) for g in GROUPS},
            semantic=dict(data.get("semantic", {})),
            semantic_refs=dict(data.get("semantic_refs", {})),
        )

    @property
    def count(self) -> int:
        return sum(len(getattr(self, g)) for g in GROUPS) + len(self.semantic)

    def color_rgb(self) -> dict[str, RGB]:
        """Color tokens that parse to sRGB (all of them, after validation)."""
        out: dict[str, RGB] = {}
        for name, value in self.color.items():
            rgb = parse_color(value)
            if rgb is not None:
                out[name] = rgb
        return out

    def theme_css(self) -> str:
        """Tailwind v4 CSS: an @theme block (new utilities) and :root overrides (shadcn vars)."""
        lines = ["/* design system: tokens.json */", "@theme {"]
        for group in GROUPS:
            prefix = THEME_PREFIX[group]
            lines += [
                f"  --{prefix}-{name}: {value};" for name, value in getattr(self, group).items()
            ]
        lines.append("}")
        if self.semantic:
            lines.append(":root {")
            lines += [f"  --{k}: {v};" for k, v in self.semantic.items()]
            lines.append("}")
        return "\n".join(lines) + "\n"

    def prompt_summary(self) -> str:
        """Compact list of the Tailwind classes these tokens create, for the generation prompt."""
        out: list[str] = []
        if self.color:
            families: dict[str, list[str]] = {}
            for name, value in self.color.items():
                fam, _, shade = name.rpartition("-")
                if fam and shade.isdigit():
                    families.setdefault(fam, []).append(f"{shade} {_short(value)}")
                else:
                    families.setdefault(name, []).append(_short(value))
            out.append("Colors (use as bg-*, text-*, border-*, ring-*, fill-*):")
            out += [f"- {fam}: {', '.join(v)}" for fam, v in families.items()]
        if self.semantic:
            pairs = [
                f"{k} = {self.semantic_refs.get(k) or _short(v)}" for k, v in self.semantic.items()
            ]
            out.append(
                "shadcn/ui theme variables set by the design system (bg-primary, "
                "text-muted-foreground, … and the vendored components use them): "
                + "; ".join(pairs)
            )
        for group, classes in (
            ("font", "font-{name}"),
            ("text", "text-{name}"),
            ("radius", "rounded-{name}"),
            ("shadow", "shadow-{name}"),
        ):
            items = getattr(self, group)
            if items:
                out.append(
                    f"{group.capitalize()} tokens ({classes.split('-')[0]}-*): "
                    + "; ".join(f"{classes.format(name=n)} = {v}" for n, v in items.items())
                )
        return "\n".join(out)


def _short(value: str) -> str:
    rgb = parse_color(value)
    return to_hex(rgb) if rgb and not value.startswith("#") else value


def _leaf(value: Any) -> Any:
    if isinstance(value, dict) and "$value" in value:
        return value["$value"]
    return value


def _flatten(group: str, node: Any, prefix: str = "") -> dict[str, str]:
    """{"brand": {"600": "#…"}} → {"brand-600": "#…"}. "DEFAULT" keys name the parent."""
    node = _leaf(node)
    if isinstance(node, str | int | float):
        if not prefix:
            raise TokenError(f"'{group}' must be an object of named tokens.")
        return {prefix: str(node).strip()}
    if not isinstance(node, dict):
        raise TokenError(f"Unsupported value in '{group}.{prefix}'.")
    out: dict[str, str] = {}
    for key, child in node.items():
        if key.startswith("$"):
            continue  # $type, $description on groups
        part = str(key).strip().lower()
        name = prefix if part == "default" and prefix else f"{prefix}-{part}" if prefix else part
        if not NAME_RE.match(name):
            raise TokenError(
                f"Token name '{group}.{name}' must use lowercase letters, digits and dashes."
            )
        out.update(_flatten(group, child, name))
    return out


def _check_value(group: str, name: str, value: str) -> str:
    ok = {
        "color": lambda v: parse_color(v) is not None and len(v) <= 60,
        "radius": lambda v: bool(LENGTH_RE.match(v)),
        "text": lambda v: bool(LENGTH_RE.match(v)),
        "font": lambda v: bool(FONT_RE.match(v)),
        "shadow": lambda v: bool(SHADOW_RE.match(v.lower())) and "url" not in v.lower(),
    }[group](value)
    if not ok:
        raise TokenError(f"Invalid {group} value for '{name}': {value!r}.")
    return value


_REF_RE = re.compile(r"^\{?(?:color\.)?([a-z0-9.-]+)\}?$")


def parse_tokens(data: Any, *, fallback_name: str = "Design system") -> DesignTokens:
    if not isinstance(data, dict):
        raise TokenError("tokens.json must be a JSON object.")
    unknown = set(data) - {"name", "description", "semantic", *GROUPS, "$schema"}
    if unknown:
        raise TokenError(
            f"Unknown top-level keys: {', '.join(sorted(unknown))}. "
            f"Expected: name, {', '.join(GROUPS)}, semantic."
        )
    name = str(data.get("name") or fallback_name).strip()[:80]
    tokens = DesignTokens(name=name)
    for group in GROUPS:
        if group in data:
            flat = _flatten(group, data[group])
            setattr(tokens, group, {n: _check_value(group, n, v) for n, v in flat.items()})

    for key, raw in (data.get("semantic") or {}).items():
        value = str(_leaf(raw)).strip()
        if key not in SEMANTIC_KEYS:
            raise TokenError(f"Unknown semantic key '{key}'. Allowed: {', '.join(SEMANTIC_KEYS)}.")
        if key == "radius":
            ref = value.strip("{}").removeprefix("radius.").replace(".", "-")
            resolved = tokens.radius.get(ref, value)
            tokens.semantic[key] = _check_value("radius", key, resolved)
            if ref in tokens.radius:
                tokens.semantic_refs[key] = f"radius-{ref}"
            continue
        m = _REF_RE.match(value.lower())
        ref = m.group(1).replace(".", "-") if m else None
        if ref and ref in tokens.color:
            tokens.semantic[key] = tokens.color[ref]
            tokens.semantic_refs[key] = ref
        else:
            tokens.semantic[key] = _check_value("color", key, value)

    if tokens.count == 0:
        raise TokenError("tokens.json has no tokens.")
    if tokens.count > MAX_TOKENS:
        raise TokenError(f"Too many tokens ({tokens.count} > {MAX_TOKENS}).")
    return tokens
