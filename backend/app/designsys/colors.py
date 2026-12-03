"""CSS color parsing and perceptual color distance (CIEDE2000), for mapping the colors measured
in a screenshot to the nearest design-system token."""

import math
import re

RGB = tuple[int, int, int]

_NUM = r"[-+]?\d*\.?\d+"


def _clamp8(v: float) -> int:
    return max(0, min(255, round(v)))


def _hex(text: str) -> RGB | None:
    m = re.fullmatch(r"#([0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})", text)
    if not m:
        return None
    h = m.group(1)
    if len(h) in (3, 4):
        h = "".join(c * 2 for c in h[:3])
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _args(text: str, fn: str) -> list[str] | None:
    m = re.fullmatch(rf"{fn}a?\((.*)\)", text)
    if not m:
        return None
    parts = re.split(r"[\s,/]+", m.group(1).strip())
    return [p for p in parts if p]


def _channel(p: str, scale: float) -> float:
    return float(p[:-1]) / 100 * scale if p.endswith("%") else float(p)


def _rgb(text: str) -> RGB | None:
    a = _args(text, "rgb")
    if not a or len(a) < 3:
        return None
    return _clamp8(_channel(a[0], 255)), _clamp8(_channel(a[1], 255)), _clamp8(_channel(a[2], 255))


def _hsl(text: str) -> RGB | None:
    a = _args(text, "hsl")
    if not a or len(a) < 3:
        return None
    h = float(a[0].removesuffix("deg")) % 360 / 360
    s, l_ = _channel(a[1], 1), _channel(a[2], 1)
    s, l_ = (s / 100 if s > 1 else s), (l_ / 100 if l_ > 1 else l_)

    def hue(p: float, q: float, t: float) -> float:
        t %= 1
        if t < 1 / 6:
            return p + (q - p) * 6 * t
        if t < 1 / 2:
            return q
        if t < 2 / 3:
            return p + (q - p) * (2 / 3 - t) * 6
        return p

    q = l_ * (1 + s) if l_ < 0.5 else l_ + s - l_ * s
    p = 2 * l_ - q
    return tuple(_clamp8(hue(p, q, h + d) * 255) for d in (1 / 3, 0, -1 / 3))  # type: ignore[return-value]


def _oklch(text: str) -> RGB | None:
    a = _args(text, "oklch")
    if not a or len(a) < 3:
        return None
    lightness = _channel(a[0], 1)
    chroma = _channel(a[1], 0.4)
    h = math.radians(float(a[2].removesuffix("deg"))) if a[2] != "none" else 0.0
    ok_a, ok_b = chroma * math.cos(h), chroma * math.sin(h)
    l_ = (lightness + 0.3963377774 * ok_a + 0.2158037573 * ok_b) ** 3
    m = (lightness - 0.1055613458 * ok_a - 0.0638541728 * ok_b) ** 3
    s = (lightness - 0.0894841775 * ok_a - 1.2914855480 * ok_b) ** 3
    lin = (
        4.0767416621 * l_ - 3.3077115913 * m + 0.2309699292 * s,
        -1.2684380046 * l_ + 2.6097574011 * m - 0.3413193965 * s,
        -0.0041960863 * l_ - 0.7034186147 * m + 1.7076147010 * s,
    )
    return tuple(_clamp8(_from_linear(c) * 255) for c in lin)  # type: ignore[return-value]


def parse_color(value: str) -> RGB | None:
    """#rgb, #rrggbb(aa), rgb(), hsl() and oklch() → sRGB. Alpha is ignored. None otherwise."""
    text = value.strip().lower()
    for parser in (_hex, _rgb, _hsl, _oklch):
        try:
            rgb = parser(text)
        except ValueError:
            return None
        if rgb is not None:
            return rgb
    return None


def to_hex(rgb: RGB) -> str:
    return "#{:02x}{:02x}{:02x}".format(*rgb)


# --- CIE Lab and CIEDE2000 -----------------------------------------------------------------


def _to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _from_linear(c: float) -> float:
    c = max(0.0, min(1.0, c))
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def to_lab(rgb: RGB) -> tuple[float, float, float]:
    r, g, b = (_to_linear(c / 255) for c in rgb)
    x = (0.4124564 * r + 0.3575761 * g + 0.1804375 * b) / 0.95047
    y = 0.2126729 * r + 0.7151522 * g + 0.0721750 * b
    z = (0.0193339 * r + 0.1191920 * g + 0.9503041 * b) / 1.08883

    def f(t: float) -> float:
        return t ** (1 / 3) if t > 216 / 24389 else (24389 / 27 * t + 16) / 116

    fx, fy, fz = f(x), f(y), f(z)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def delta_e(c1: RGB, c2: RGB) -> float:
    """CIEDE2000 color difference. About 1 is barely visible; above 10 is a different color."""
    l1, a1, b1 = to_lab(c1)
    l2, a2, b2 = to_lab(c2)
    c_bar = (math.hypot(a1, b1) + math.hypot(a2, b2)) / 2
    g = 0.5 * (1 - math.sqrt(c_bar**7 / (c_bar**7 + 25**7)))
    a1p, a2p = a1 * (1 + g), a2 * (1 + g)
    c1p, c2p = math.hypot(a1p, b1), math.hypot(a2p, b2)
    h1p = math.degrees(math.atan2(b1, a1p)) % 360 if c1p else 0.0
    h2p = math.degrees(math.atan2(b2, a2p)) % 360 if c2p else 0.0

    dl = l2 - l1
    dc = c2p - c1p
    dh = h2p - h1p
    if c1p * c2p == 0:
        dh = 0.0
    elif dh > 180:
        dh -= 360
    elif dh < -180:
        dh += 360
    dH = 2 * math.sqrt(c1p * c2p) * math.sin(math.radians(dh / 2))

    l_bar = (l1 + l2) / 2
    cp_bar = (c1p + c2p) / 2
    if c1p * c2p == 0:
        hp_bar = h1p + h2p
    elif abs(h1p - h2p) <= 180:
        hp_bar = (h1p + h2p) / 2
    else:
        hp_bar = (h1p + h2p + 360) / 2 if h1p + h2p < 360 else (h1p + h2p - 360) / 2

    t = (
        1
        - 0.17 * math.cos(math.radians(hp_bar - 30))
        + 0.24 * math.cos(math.radians(2 * hp_bar))
        + 0.32 * math.cos(math.radians(3 * hp_bar + 6))
        - 0.20 * math.cos(math.radians(4 * hp_bar - 63))
    )
    d_theta = 30 * math.exp(-(((hp_bar - 275) / 25) ** 2))
    rc = 2 * math.sqrt(cp_bar**7 / (cp_bar**7 + 25**7))
    sl = 1 + 0.015 * (l_bar - 50) ** 2 / math.sqrt(20 + (l_bar - 50) ** 2)
    sc = 1 + 0.045 * cp_bar
    sh = 1 + 0.015 * cp_bar * t
    rt = -math.sin(math.radians(2 * d_theta)) * rc
    return math.sqrt((dl / sl) ** 2 + (dc / sc) ** 2 + (dH / sh) ** 2 + rt * (dc / sc) * (dH / sh))
