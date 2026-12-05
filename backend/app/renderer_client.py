"""HTTP client for the Node render service (renderer/)."""

import base64
from typing import Any, Literal

import httpx
from pydantic import BaseModel

from app.images import Viewport


class RendererError(Exception):
    pass


class BuildError(BaseModel):
    message: str
    file: str | None = None
    line: int | None = None
    column: int | None = None


class A11yViolation(BaseModel):
    id: str
    impact: str | None = None
    help: str = ""
    nodes: int = 0


class A11yResult(BaseModel):
    """axe-core (WCAG 2 A/AA) results for a render."""

    violations: list[A11yViolation] = []
    error: str | None = None


class RenderResult(BaseModel):
    ok: bool
    html: str | None
    screenshot_png_b64: str | None
    build_errors: list[BuildError]
    console_errors: list[str]
    timings: dict[str, Any]
    a11y: A11yResult | None = None  # renderer ≥ 0.6 with `a11y=True`


class DiffRegion(BaseModel):
    x: int
    y: int
    width: int
    height: int
    pixel_mismatch: float
    ssim: float
    severity: Literal["high", "medium", "low"]


class DiffResult(BaseModel):
    width: int
    height: int
    pixel_score: float
    ssim: float
    diff_pixels: int
    heatmap_png_b64: str
    regions: list[DiffRegion]
    size_mismatch: dict[str, Any] | None = None
    timings: dict[str, Any]


class RendererClient:
    def __init__(self, base_url: str, timeout_s: float = 60.0):
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_s

    async def render(
        self,
        files: dict[str, str],
        viewport: Viewport,
        *,
        theme_css: str | None = None,
        a11y: bool = False,
    ) -> RenderResult:
        payload: dict[str, Any] = {"files": files, "viewport": viewport.model_dump()}
        if theme_css:
            payload["theme_css"] = theme_css
        if a11y:  # only sent when asked: older renderers reject unknown fields
            payload["a11y"] = True
        data = await self._post("/render", payload)
        return RenderResult.model_validate(data)

    async def diff(self, original_png: bytes, render_png: bytes) -> DiffResult:
        data = await self._post(
            "/diff",
            {
                "original_png_b64": base64.b64encode(original_png).decode("ascii"),
                "render_png_b64": base64.b64encode(render_png).decode("ascii"),
            },
        )
        return DiffResult.model_validate(data)

    async def export(
        self, files: dict[str, str], *, theme_css: str | None = None, title: str | None = None
    ) -> dict[str, str]:
        """The files as a standalone Vite project (path → text). RendererError if they don't
        build (the renderer answers 422 with the build errors)."""
        payload: dict[str, Any] = {"files": files}
        if theme_css:
            payload["theme_css"] = theme_css
        if title:
            payload["title"] = title[:120]
        data = await self._post("/export", payload)
        return data["files"]

    async def _post(self, path: str, payload: dict[str, Any]) -> Any:
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.post(f"{self._base_url}{path}", json=payload)
                resp.raise_for_status()
        except httpx.HTTPStatusError as e:
            raise RendererError(
                f"Render service returned HTTP {e.response.status_code} for {path}."
            ) from e
        except httpx.HTTPError as e:
            raise RendererError(f"Render service unreachable at {self._base_url}.") from e
        return resp.json()
