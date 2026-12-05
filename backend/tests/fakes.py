"""Test doubles: a scripted LLM provider and renderer, so tests never call real services."""

import asyncio
import base64
import io
from collections.abc import Sequence

from PIL import Image

from app.agent.schemas import (
    BBox,
    CodeEdit,
    CodeEdits,
    ColorToken,
    Critique,
    CritiqueIssue,
    LayoutAnalysis,
    Section,
    TypographyToken,
)
from app.images import Viewport
from app.llm.base import Effort, LLMCall, LLMImage, OnText, T, Usage
from app.renderer_client import (
    A11yResult,
    A11yViolation,
    BuildError,
    DiffRegion,
    DiffResult,
    RendererError,
    RenderResult,
)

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
        icons=["check mark"],
        ambiguities=[],
        questions=[],
    )


def critique(similarity: float, n_issues: int = 3, tag: str = "") -> Critique:
    return Critique(
        similarity=similarity,
        summary="Close, with spacing differences",
        issues=[
            CritiqueIssue(
                title=f"Issue {i + 1}{tag}",
                category="spacing",
                severity="high" if i == 0 else "medium",
                region=BBox(x=0.1 * i, y=0.1, width=0.2, height=0.2),
                observed="cards are 400px wide",
                expected="cards are 320px wide",
                fix="use w-[320px]",
            )
            for i in range(n_issues)
        ],
    )


def tweak_edit(n: int) -> CodeEdits:
    """An edit that applies to GENERATED_ANSWER and to every earlier tweak of it."""
    return CodeEdits(
        edits=[CodeEdit(find="Pricing</div>", replace=f"Pricing</div>{{/* p{n} */}}", reason="x")]
    )


def make_call(step: str, cost: float = 0.01) -> LLMCall:
    return LLMCall(
        step=step,
        provider="fake",
        model="fake-model",
        usage=Usage(input_tokens=1000, output_tokens=200),
        cost_usd=cost,
        list_cost_usd=cost,
        latency_ms=5,
        stop_reason="end_turn",
    )


class FakeProvider:
    """Answers by step. `critiques` and `patches` are consumed in order (the last one repeats);
    `errors` maps a step name to an exception raised on its N-th call (1-based) or every call."""

    name = "fake"
    model = "fake-model"

    def __init__(
        self,
        answer: str = GENERATED_ANSWER,
        structured_error: Exception | None = None,
        critiques: Sequence[float | Critique] = (0.8,),
        patches: Sequence[CodeEdits] | None = None,
        repairs: Sequence[CodeEdits] | None = None,
        errors: dict[str, tuple[int | None, Exception]] | None = None,
        analysis: LayoutAnalysis | None = None,
        gate: "asyncio.Event | None" = None,
    ):
        self.analysis = analysis
        self.gate = gate  # generate waits for it (to simulate a server stopping mid-run)
        self.images: dict[str, list[int]] = {}  # step → number of images per call
        self.answer = answer
        self.structured_error = structured_error
        self.critiques = list(critiques)
        self.patches = list(patches) if patches is not None else None
        self.repairs = list(repairs) if repairs is not None else None
        self.errors = errors or {}
        self.calls: list[str] = []
        self.prompts: dict[str, list[str]] = {}
        self.key_error: Exception | None = None  # check_key raises it (BYOK tests)
        self.key_checks = 0

    async def check_key(self) -> None:
        self.key_checks += 1
        if self.key_error:
            raise self.key_error

    def _count(self, step: str) -> int:
        return self.calls.count(step)

    def _maybe_fail(self, step: str) -> None:
        if step in self.errors:
            nth, error = self.errors[step]
            if nth is None or nth == self._count(step):
                raise error

    @staticmethod
    def _pick(items: list, i: int):  # noqa: ANN205
        return items[min(i, len(items) - 1)]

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
        self.prompts.setdefault(step, []).append(prompt)
        self.images.setdefault(step, []).append(len(images))
        if self.structured_error:
            raise self.structured_error
        self._maybe_fail(step)
        n = self._count(step)
        if schema is LayoutAnalysis:
            result = self.analysis or sample_analysis()
        elif schema is Critique:
            c = self._pick(self.critiques, n - 1)
            result = c if isinstance(c, Critique) else critique(c)
        elif schema is CodeEdits and step == "patch":
            result = self._pick(self.patches, n - 1) if self.patches else tweak_edit(n)
        elif schema is CodeEdits:
            result = self._pick(self.repairs, n - 1) if self.repairs else tweak_edit(100 + n)
        else:
            raise AssertionError(f"unexpected schema {schema}")
        return schema.model_validate(result.model_dump()), make_call(step)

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
        self.prompts.setdefault(step, []).append(prompt)
        self._maybe_fail(step)
        if self.gate is not None and step == "generate":
            await self.gate.wait()
        if on_text:
            for i in range(0, len(self.answer), 20):
                await on_text(self.answer[i : i + 20])
        return self.answer, make_call(step)


class FakeRenderer:
    """`renders` scripts each render: "ok", "runtime" (screenshot + console error) or "build"
    (no screenshot). `scores` scripts each diff as (ssim, pixel_score). The last entry repeats."""

    def __init__(
        self,
        ok: bool = True,
        diff_error: bool = False,
        renders: Sequence[str] | None = None,
        scores: Sequence[tuple[float, float]] = ((0.75, 0.9),),
    ):
        self.renders = list(renders) if renders else ["ok" if ok else "runtime"]
        self.scores = list(scores)
        self.theme_css: list[str | None] = []
        self.diff_error = diff_error
        self.requests: list[tuple[dict[str, str], Viewport]] = []
        self.diff_requests: list[tuple[bytes, bytes]] = []

    async def export(self, files, *, theme_css=None, title=None):  # noqa: ANN001, ANN201
        self.exported = {"files": files, "theme_css": theme_css, "title": title}
        return {"package.json": "{}", **{f"src/{k}": v for k, v in files.items()}}

    async def render(
        self,
        files: dict[str, str],
        viewport: Viewport,
        *,
        theme_css: str | None = None,
        a11y: bool = False,
    ) -> RenderResult:
        self.requests.append((files, viewport))
        self.theme_css.append(theme_css)
        kind = self.renders[min(len(self.requests) - 1, len(self.renders) - 1)]
        if kind == "build":
            return RenderResult(
                ok=False,
                html=None,
                screenshot_png_b64=None,
                build_errors=[BuildError(message="Unexpected token", file="App.tsx", line=2)],
                console_errors=[],
                timings={"bundle_ms": 1, "render_ms": None},
            )
        return RenderResult(
            ok=kind == "ok",
            html="<!doctype html><div id='root'></div>",
            screenshot_png_b64=base64.b64encode(
                png_bytes(viewport.width, viewport.height)
            ).decode(),
            build_errors=[],
            console_errors=[] if kind == "ok" else ["Uncaught: boom"],
            timings={"bundle_ms": 1, "render_ms": 2},
            a11y=A11yResult(violations=[A11yViolation(id="image-alt", impact="critical", nodes=1)])
            if a11y
            else None,
        )

    async def diff(self, original_png: bytes, render_png: bytes) -> DiffResult:
        self.diff_requests.append((original_png, render_png))
        if self.diff_error:
            raise RendererError("Render service returned HTTP 500 for /diff.")
        ssim, pixel = self.scores[min(len(self.diff_requests) - 1, len(self.scores) - 1)]
        return DiffResult(
            width=400,
            height=300,
            pixel_score=pixel,
            ssim=ssim,
            diff_pixels=12000,
            heatmap_png_b64=base64.b64encode(png_bytes(400, 300, "red")).decode(),
            regions=[
                DiffRegion(
                    x=0, y=0, width=80, height=80, pixel_mismatch=0.3, ssim=0.5, severity="high"
                )
            ],
            timings={"diff_ms": 3},
        )


# --- RAG ----------------------------------------------------------------------------------


class FakeEmbedder:
    """Deterministic bag-of-words embedding: each word adds 1 to a hashed dimension. Texts that
    share words get a high cosine similarity, which is enough to test retrieval plumbing."""

    name = "fake-bow"
    dim = 256

    def _vec(self, text: str) -> list[float]:
        import hashlib
        import math
        import re

        v = [0.0] * self.dim
        for w in re.findall(r"[a-z0-9]+", text.lower()):
            v[int(hashlib.md5(w.encode()).hexdigest(), 16) % self.dim] += 1.0
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / norm for x in v]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vec(text)


class FakeReranker:
    """Scores by how many query words appear in the document (minus a constant, so unrelated
    documents fall below the retrieval threshold)."""

    name = "fake-overlap"

    def score(self, query: str, documents: list[str]) -> list[float]:
        import re

        words = set(re.findall(r"[a-z0-9]+", query.lower()))
        return [
            float(len(words & set(re.findall(r"[a-z0-9]+", d.lower())))) * 2 - 6 for d in documents
        ]


class FakeRag:
    """Stands in for RagService in agent-loop tests."""

    def __init__(self, context: str = 'import { Button } from "@/components/ui/button"'):
        self.context = context
        self.analyses = []
        self.design_systems = []

    async def retrieve(self, analysis, design_system=None):
        self.analyses.append(analysis)
        self.design_systems.append(design_system)
        return {
            "mode": "rerank",
            "queries": [{"query": "heading", "kind": "component", "hits": []}],
            "components": [{"name": "button", "score": 3.2, "queries": ["heading"]}],
            "icons": [{"query": "check mark", "names": ["Check"]}],
            "context": self.context,
            "chars": len(self.context),
            "ms": 12,
        }


class FakeImageEmbedder:
    """Deterministic "CLIP": the image shrunk to 8×8 RGB, as a 192-dim vector."""

    name = "fake-clip"
    dim = 192

    def embed_image(self, png: bytes) -> list[float]:
        import io

        from PIL import Image

        with Image.open(io.BytesIO(png)) as img:
            small = img.convert("RGB").resize((8, 8))
            return [c / 255 + 0.01 for c in small.tobytes()]


class FakeDesignSystems:
    """Stands in for DesignSystemService in run tests (only `get` is used)."""

    def __init__(self, *systems):
        self.systems = {ds.id: ds for ds in systems}
        self.created = 0

    async def get(self, ds_id):
        return self.systems.get(ds_id)

    async def list(self):
        return [ds.summary() for ds in self.systems.values()]

    async def create(self, tokens_raw, files, name=None):
        import json
        from datetime import datetime

        from app.designsys.service import DesignSystem
        from app.designsys.tokens import parse_tokens

        tokens = parse_tokens(json.loads(tokens_raw))
        self.created += 1
        ds = DesignSystem(
            id=f"{self.created:012x}",
            name=name or tokens.name,
            tokens=tokens,
            files=files,
            created_at=datetime.now().astimezone(),
        )
        self.systems[ds.id] = ds
        return ds


class FakeExamples:
    """Stands in for ExampleStore in agent-loop tests."""

    min_score = 0.85

    def __init__(self, examples=()):
        self.examples = list(examples)
        self.queries = []
        self.saved = []

    async def save(self, **kwargs):
        self.saved.append(kwargs)

    async def similar(self, image_png, analysis, *, k=2, exclude_run_id=None, **_):
        self.queries.append((analysis, k, exclude_run_id))
        return self.examples[:k]

    async def has(self, run_id):
        return False

    async def count(self):
        return len(self.examples)
