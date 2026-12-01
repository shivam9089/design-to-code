"""HTTP client for the Node render service (renderer/)."""

from typing import Any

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


class RenderResult(BaseModel):
    ok: bool
    html: str | None
    screenshot_png_b64: str | None
    build_errors: list[BuildError]
    console_errors: list[str]
    timings: dict[str, Any]


class RendererClient:
    def __init__(self, base_url: str, timeout_s: float = 60.0):
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_s

    async def render(self, files: dict[str, str], viewport: Viewport) -> RenderResult:
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.post(
                    f"{self._base_url}/render",
                    json={"files": files, "viewport": viewport.model_dump()},
                )
                resp.raise_for_status()
        except httpx.HTTPStatusError as e:
            raise RendererError(f"Render service returned HTTP {e.response.status_code}.") from e
        except httpx.HTTPError as e:
            raise RendererError(f"Render service unreachable at {self._base_url}.") from e
        return RenderResult.model_validate(resp.json())
