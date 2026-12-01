"""Structured output schemas. All fields are required and extra keys are forbidden, so the JSON
schema sent to the model is strict (`additionalProperties: false`)."""

from pydantic import BaseModel, ConfigDict


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BBox(Strict):
    """Position as fractions (0–1) of the full screenshot."""

    x: float
    y: float
    width: float
    height: float


class Section(Strict):
    name: str
    purpose: str
    layout: str
    components: list[str]
    visible_text: list[str]
    bbox: BBox


class ColorToken(Strict):
    hex: str
    usage: str


class TypographyToken(Strict):
    role: str
    size_px: int
    weight: int
    line_height_px: int
    family_hint: str


class LayoutAnalysis(Strict):
    summary: str
    page_type: str
    background_hex: str
    overall_layout: str
    sections: list[Section]
    colors: list[ColorToken]
    typography: list[TypographyToken]
    spacing_and_shape: str
    ambiguities: list[str]
