"""Upload validation and normalization for screenshots."""

import io
from dataclasses import dataclass

from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
ALLOWED_FORMATS = {"PNG", "JPEG", "WEBP"}
LLM_MAX_EDGE = 1600  # long edge of the copy sent to the model
MIN_VIEWPORT_WIDTH, MAX_VIEWPORT_WIDTH = 320, 1920
MIN_VIEWPORT_HEIGHT, MAX_VIEWPORT_HEIGHT = 200, 8000


class ImageValidationError(ValueError):
    pass


class Viewport(BaseModel):
    width: int
    height: int


@dataclass(frozen=True)
class NormalizedImage:
    original_png: bytes  # full resolution, re-encoded (strips metadata / anything odd)
    reference_png: bytes  # resized to the viewport: what renders are compared against
    llm_png: bytes  # downscaled copy for the model
    original_size: tuple[int, int]
    viewport: Viewport


def _to_png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def llm_copy(png: bytes) -> bytes:
    """Downscaled copy of a render for the model (same size limit as the upload copy)."""
    img = Image.open(io.BytesIO(png)).convert("RGB")
    img.thumbnail((LLM_MAX_EDGE, LLM_MAX_EDGE), Image.Resampling.LANCZOS)
    return _to_png(img)


def crop_region(png: bytes, region: dict[str, float], pad: float = 0.04) -> bytes:
    """Close-up of a region given in fractions (0–1) of the image, with some context around it.
    Small regions are upscaled (up to 3×) so details stay legible for the model."""
    img = Image.open(io.BytesIO(png)).convert("RGB")
    w, h = img.size
    x0 = max(0.0, region["x"] - pad) * w
    y0 = max(0.0, region["y"] - pad) * h
    x1 = min(1.0, region["x"] + region["width"] + pad) * w
    y1 = min(1.0, region["y"] + region["height"] + pad) * h
    box = (int(x0), int(y0), max(int(x0) + 1, round(x1)), max(int(y0) + 1, round(y1)))
    crop = img.crop(box)
    scale = min(3.0, 600 / max(crop.size))
    if scale > 1:
        crop = crop.resize(
            (round(crop.width * scale), round(crop.height * scale)), Image.Resampling.LANCZOS
        )
    crop.thumbnail((LLM_MAX_EDGE, LLM_MAX_EDGE), Image.Resampling.LANCZOS)
    return _to_png(crop)


def infer_viewport(width: int, height: int, requested_width: int | None = None) -> Viewport:
    """CSS viewport for the render. Very wide images are assumed to be 2x (retina) captures."""
    if requested_width is not None:
        css_width = requested_width
    elif width > MAX_VIEWPORT_WIDTH:
        css_width = width // 2
    else:
        css_width = width
    css_width = max(MIN_VIEWPORT_WIDTH, min(MAX_VIEWPORT_WIDTH, css_width))
    css_height = round(height * css_width / width)
    css_height = max(MIN_VIEWPORT_HEIGHT, min(MAX_VIEWPORT_HEIGHT, css_height))
    return Viewport(width=css_width, height=css_height)


def normalize_upload(data: bytes, requested_width: int | None = None) -> NormalizedImage:
    if len(data) > MAX_UPLOAD_BYTES:
        raise ImageValidationError("Image is larger than 10 MB.")
    try:
        img = Image.open(io.BytesIO(data))
        if img.format not in ALLOWED_FORMATS:
            raise ImageValidationError("Only PNG, JPEG and WebP images are supported.")
        img.load()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError) as e:
        raise ImageValidationError("The file is not a valid image.") from e

    img = ImageOps.exif_transpose(img)
    # Flatten transparency onto white, like a browser page background.
    if img.mode in ("RGBA", "LA", "P"):
        rgba = img.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.getchannel("A"))
        img = background
    else:
        img = img.convert("RGB")

    width, height = img.size
    if width < 100 or height < 100:
        raise ImageValidationError("Image is too small (minimum 100×100 px).")
    viewport = infer_viewport(width, height, requested_width)

    reference = img.resize((viewport.width, viewport.height), Image.Resampling.LANCZOS)
    llm_copy = img.copy()
    llm_copy.thumbnail((LLM_MAX_EDGE, LLM_MAX_EDGE), Image.Resampling.LANCZOS)

    return NormalizedImage(
        original_png=_to_png(img),
        reference_png=_to_png(reference),
        llm_png=_to_png(llm_copy),
        original_size=(width, height),
        viewport=viewport,
    )
