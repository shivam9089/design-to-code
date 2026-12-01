import io

import pytest
from PIL import Image

from app.agent import prompts
from app.agent.code import CodeExtractionError, extract_code
from app.images import ImageValidationError, infer_viewport, normalize_upload
from tests.fakes import png_bytes


class TestExtractCode:
    def test_fenced_block(self):
        text = "Here you go:\n```tsx\nexport default function App() {}\n```\nDone."
        assert extract_code(text) == "export default function App() {}\n"

    def test_picks_longest_block(self):
        text = "```ts\nconst x = 1\n```\n```tsx\nexport default function App() { return null }\n```"
        assert "export default" in extract_code(text)

    def test_unclosed_fence(self):
        assert extract_code("```tsx\nexport default function App() {}").startswith("export")

    def test_bare_code(self):
        assert extract_code("export default function App() {}").startswith("export")

    def test_missing_default_export(self):
        with pytest.raises(CodeExtractionError):
            extract_code("```tsx\nfunction App() {}\n```")


class TestImages:
    def test_viewport_inference(self):
        assert infer_viewport(1440, 900).model_dump() == {"width": 1440, "height": 900}
        assert infer_viewport(2880, 1800).model_dump() == {"width": 1440, "height": 900}  # retina
        assert infer_viewport(1000, 500, requested_width=500).model_dump() == {
            "width": 500,
            "height": 250,
        }

    def test_normalize_flattens_alpha_and_resizes(self):
        buf = io.BytesIO()
        Image.new("RGBA", (2400, 1200), (0, 0, 0, 0)).save(buf, format="PNG")
        out = normalize_upload(buf.getvalue())

        assert out.viewport.model_dump() == {"width": 1200, "height": 600}
        reference = Image.open(io.BytesIO(out.reference_png))
        assert reference.size == (1200, 600)
        assert reference.getpixel((10, 10)) == (255, 255, 255)  # transparent → white
        assert max(Image.open(io.BytesIO(out.llm_png)).size) <= 1600

    def test_rejects_bad_input(self):
        with pytest.raises(ImageValidationError):
            normalize_upload(b"definitely not an image")
        with pytest.raises(ImageValidationError):
            normalize_upload(png_bytes(50, 50))


class TestPrompts:
    def test_templates_render(self):
        analyze = prompts.render("analyze", width=800, height=600)
        assert "800×600" in analyze
        generate = prompts.render("generate", width=800, height=600, analysis_json="{}")
        assert "w-[800px] h-[600px]" in generate
        assert "${" not in generate
        assert prompts.system_prompt().startswith("You are")

    def test_missing_variable_fails_loudly(self):
        with pytest.raises(KeyError):
            prompts.render("generate", width=1)
