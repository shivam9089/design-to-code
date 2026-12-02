import base64
import json

import httpx
import pytest

from app.renderer_client import RendererClient, RendererError

DIFF_RESPONSE = {
    "width": 400,
    "height": 300,
    "pixel_score": 0.95,
    "ssim": 0.9,
    "diff_pixels": 600,
    "heatmap_png_b64": "aGVhdA==",
    "regions": [
        {
            "x": 0,
            "y": 0,
            "width": 25,
            "height": 25,
            "pixel_mismatch": 0.4,
            "ssim": 0.6,
            "severity": "high",
        }
    ],
    "size_mismatch": None,
    "timings": {"diff_ms": 12},
}


@pytest.fixture
def patch_transport(monkeypatch):
    def install(handler):
        original = httpx.AsyncClient.__init__

        def init(self, *args, **kwargs):
            kwargs["transport"] = httpx.MockTransport(handler)
            original(self, *args, **kwargs)

        monkeypatch.setattr(httpx.AsyncClient, "__init__", init)

    return install


async def test_diff_sends_base64_images_and_parses_result(patch_transport):
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=DIFF_RESPONSE)

    patch_transport(handler)
    result = await RendererClient("http://renderer.test").diff(b"orig", b"rend")

    assert seen["path"] == "/diff"
    assert base64.b64decode(seen["body"]["original_png_b64"]) == b"orig"
    assert base64.b64decode(seen["body"]["render_png_b64"]) == b"rend"
    assert result.ssim == 0.9 and result.regions[0].severity == "high"


async def test_diff_http_error_is_a_renderer_error(patch_transport):
    patch_transport(lambda _r: httpx.Response(422, json={"error": "bad image"}))
    with pytest.raises(RendererError, match="422"):
        await RendererClient("http://renderer.test").diff(b"a", b"b")
