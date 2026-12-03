"""Structured output schemas. All fields are required and extra keys are forbidden, so the JSON
schema sent to the model is strict (`additionalProperties: false`)."""

from typing import Literal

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


class ClarifyQuestion(Strict):
    """A multiple-choice question for the user about something the screenshot leaves open."""

    question: str  # e.g. "Is the 'Monthly / Yearly' control a toggle switch or two tabs?"
    options: list[str]  # 2–4 short answers
    default: str  # the most likely option (used when the user skips the question)
    impact: Literal["high", "low"]  # high: the answer changes what gets built
    region: BBox  # where it is, as fractions of the screenshot


class LayoutAnalysis(Strict):
    summary: str
    page_type: str
    background_hex: str
    overall_layout: str
    sections: list[Section]
    colors: list[ColorToken]
    typography: list[TypographyToken]
    spacing_and_shape: str
    # Each distinct icon, described by what it depicts ("check mark", "magnifying glass"), so
    # the retrieve step can look up a matching icon name.
    icons: list[str]
    ambiguities: list[str]
    # Ambiguities worth asking the user about (interactive runs ask the high-impact ones).
    questions: list[ClarifyQuestion]


# --- Critique (evaluate step) -------------------------------------------------------------

IssueCategory = Literal[
    "layout", "spacing", "size", "color", "typography", "content", "missing", "extra", "other"
]
Severity = Literal["high", "medium", "low"]


class CritiqueIssue(Strict):
    title: str  # short and specific, e.g. "Pricing cards too wide"
    category: IssueCategory
    severity: Severity
    region: BBox  # where it is in the original, as fractions of the screenshot
    observed: str  # what the render shows
    expected: str  # what the original shows
    fix: str  # concrete code-level change, e.g. "max-w-[1040px] on the card grid"


class Critique(Strict):
    similarity: float  # 0–1: how close the render looks to the original overall
    summary: str
    issues: list[CritiqueIssue]  # most important first


# --- Code edits (patch and repair steps) --------------------------------------------------


class CodeEdit(Strict):
    find: str  # exact snippet from the current file (unique, a few lines)
    replace: str
    reason: str


class CodeEdits(Strict):
    edits: list[CodeEdit]
