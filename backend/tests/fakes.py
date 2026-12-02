"""Test doubles: a scripted LLM provider and renderer, so tests never call real services."""

import base64
import io
from collections.abc import Sequence

from PIL import Image

from app.agent.schemas import BBox, ColorToken, LayoutAnalysis, Section, TypographyToken
from app.images import Viewport
from app.llm.base import Effort, LLMCall, LLMImage, OnText, T, Usage
from app.renderer_client import DiffRegion, DiffResult, RendererError, RenderResult

GENERATED_ANSWER = """```tsx
export default function App() {
  return <div className="w-[400px] h-[300px] bg-white">Pricing</div>
}
```"""


def png_bytes(width: int = 400, height: int = 300, color: str = "white") -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color).save(buf, format="PNG")
    return buf.getvalue()


def sample_analysis() -> LayoutAnalysis:
    return LayoutAnalysis(
        summary="A pricing card",
        page_type="pricing page",
        background_hex="#ffffff",
        overall_layout="single centered column",
        sections=[
            Section(
                name="hero",
                purpose="headline",
                layout="centered",
                components=["heading"],
                visible_text=["Pricing"],
                bbox=BBox(x=0, y=0, width=1, height=0.3),
            )
        ],
        colors=[ColorToken(hex="#ffffff", usage="background")],
        typography=[
            TypographyToken(
                role="h1", size_px=32, weight=700, line_height_px=40, family_hint="sans"
            )
        ],
        spacing_and_shape="8px rhythm, rounded-lg cards",
        ambiguities=[],
    )


def make_call(step: str, cost: float = 0.01) -> LLMCall:
    return LLMCall(
        step=step,
        provider="fake",
        model="fake-model",
        usage=Usage(input_tokens=1000, output_tokens=200),
        cost_usd=cost,
        latency_ms=5,
        stop_reason="end_turn",
    )


class FakeProvider:
    name = "fake"
    model = "fake-model"

    def __init__(self, answer: str = GENERATED_ANSWER, structured_error: Exception | None = None):
        self.answer = answer
        self.structured_error = structured_error
        self.calls: list[str] = []

    async def generate_structured(
        self,
        *,
        step: str,
        system: str,
        prompt: str,
        schema: type[T],
        images: Sequence[LLMImage] = (),
        effort: Effort = "high",
    ) -> tuple[T, LLMCall]:
        self.calls.append(step)
        if self.structured_error:
            raise self.structured_error
        return schema.model_validate(sample_analysis().model_dump()), make_call(step)

    async def stream_text(
        self,
        *,
        step: str,
        system: str,
        prompt: str,
        images: Sequence[LLMImage] = (),
        effort: Effort = "high",
        on_text: OnText | None = None,
    ) -> tuple[str, LLMCall]:
        self.calls.append(step)
        if on_text:
            for i in range(0, len(self.answer), 20):
                await on_text(self.answer[i : i + 20])
        return self.answer, make_call(step)


class FakeRenderer:
    def __init__(self, ok: bool = True, diff_error: bool = False):
        self.ok = ok
        self.diff_error = diff_error
        self.requests: list[tuple[dict[str, str], Viewport]] = []
        self.diff_requests: list[tuple[bytes, bytes]] = []

    async def diff(self, original_png: bytes, render_png: bytes) -> DiffResult:
        self.diff_requests.append((original_png, render_png))
        if self.diff_error:
            raise RendererError("Render service returned HTTP 500 for /diff.")
        return DiffResult(
            width=400,
            height=300,
            pixel_score=0.9,
            ssim=0.75,
            diff_pixels=12000,
            heatmap_png_b64=base64.b64encode(png_bytes(400, 300, "red")).decode(),
            regions=[
                DiffRegion(
                    x=0, y=0, width=80, height=80, pixel_mismatch=0.3, ssim=0.5, severity="high"
                )
            ],
            timings={"diff_ms": 3},
        )

    async def render(self, files: dict[str, str], viewport: Viewport) -> RenderResult:
        self.requests.append((files, viewport))
        return RenderResult(
            ok=self.ok,
            html="<!doctype html><div id='root'></div>",
            screenshot_png_b64=base64.b64encode(
                png_bytes(viewport.width, viewport.height)
            ).decode(),
            build_errors=[],
            console_errors=[] if self.ok else ["Uncaught: boom"],
            timings={"bundle_ms": 1, "render_ms": 2},
        )
