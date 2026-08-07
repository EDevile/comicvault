"""Server side page processing: scaling, image filters, auto-crop and panels."""

from __future__ import annotations

import io

from PIL import Image, ImageEnhance, ImageOps

RESAMPLERS = {
    "nearest": Image.NEAREST,
    "bilinear": Image.BILINEAR,
    "bicubic": Image.BICUBIC,
    "lanczos": Image.LANCZOS,
}


def load(data: bytes) -> Image.Image:
    image = Image.open(io.BytesIO(data))
    return image.convert("RGB")


def encode(image: Image.Image, quality: int = 88) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=quality)
    return buffer.getvalue()


def auto_crop(image: Image.Image, threshold: int = 24) -> Image.Image:
    """Remove the uniform (usually white) margins around a scanned page."""
    grayscale = ImageOps.grayscale(image)
    inverted = ImageOps.invert(grayscale) if _is_light_border(grayscale) else grayscale
    box = inverted.point(lambda value: 255 if value > threshold else 0).getbbox()
    if not box:
        return image
    left, top, right, bottom = box
    if (right - left) < image.width * 0.35 or (bottom - top) < image.height * 0.35:
        return image
    return image.crop(box)


def _is_light_border(grayscale: Image.Image) -> bool:
    width, height = grayscale.size
    samples = [
        grayscale.getpixel((0, 0)),
        grayscale.getpixel((width - 1, 0)),
        grayscale.getpixel((0, height - 1)),
        grayscale.getpixel((width - 1, height - 1)),
    ]
    return sum(samples) / len(samples) > 127


def apply_filters(
    image: Image.Image,
    brightness: float = 0,
    contrast: float = 0,
    gamma: float = 1.0,
    grayscale: bool = False,
    invert: bool = False,
    sharpen: float = 0,
) -> Image.Image:
    """Apply the real-time image adjustments offered by the reader."""
    if brightness:
        image = ImageEnhance.Brightness(image).enhance(1 + float(brightness) / 100.0)
    if contrast:
        image = ImageEnhance.Contrast(image).enhance(1 + float(contrast) / 100.0)
    if gamma and abs(float(gamma) - 1.0) > 1e-3:
        exponent = 1.0 / float(gamma)
        table = [min(255, int((value / 255.0) ** exponent * 255)) for value in range(256)]
        image = image.point(table * len(image.getbands()))
    if sharpen:
        image = ImageEnhance.Sharpness(image).enhance(1 + float(sharpen))
    if grayscale:
        image = ImageOps.grayscale(image).convert("RGB")
    if invert:
        image = ImageOps.invert(image)
    return image


def auto_filter(image: Image.Image) -> Image.Image:
    """One click enhancement for old or badly scanned comics."""
    return ImageEnhance.Sharpness(ImageOps.autocontrast(image, cutoff=1)).enhance(1.3)


def resize(image: Image.Image, width: int | None, interpolation: str = "lanczos") -> Image.Image:
    if not width or width >= image.width:
        return image
    resampler = RESAMPLERS.get(interpolation, Image.LANCZOS)
    height = max(1, int(image.height * (width / image.width)))
    return image.resize((width, height), resampler)


def detect_panels(image: Image.Image, min_ratio: float = 0.06) -> list[dict]:
    """Split a page into panels using gutter (blank row/column) detection.

    Returns normalised boxes in reading order, used by the panel-by-panel mode.
    """
    grayscale = ImageOps.grayscale(image)
    width, height = grayscale.size
    scale = 900 / max(width, height) if max(width, height) > 900 else 1.0
    if scale < 1.0:
        grayscale = grayscale.resize((int(width * scale), int(height * scale)), Image.BILINEAR)
    small_width, small_height = grayscale.size
    binary = grayscale.point(lambda value: 0 if value > 200 else 1)
    pixels = binary.load()

    row_ink = [sum(pixels[x, y] for x in range(small_width)) for y in range(small_height)]
    bands = _segments(row_ink, small_width * 0.01, small_height * min_ratio)
    panels: list[dict] = []
    for top, bottom in bands:
        column_ink = [sum(pixels[x, y] for y in range(top, bottom)) for x in range(small_width)]
        columns = _segments(column_ink, (bottom - top) * 0.01, small_width * min_ratio)
        for left, right in columns or [(0, small_width)]:
            panels.append(
                {
                    "x": left / small_width,
                    "y": top / small_height,
                    "w": (right - left) / small_width,
                    "h": (bottom - top) / small_height,
                }
            )
    if not panels:
        panels = [{"x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0}]
    return panels


def _segments(profile: list[float], ink_threshold: float, min_size: float) -> list[tuple[int, int]]:
    segments: list[tuple[int, int]] = []
    start: int | None = None
    for index, value in enumerate(profile):
        has_ink = value > ink_threshold
        if has_ink and start is None:
            start = index
        elif not has_ink and start is not None:
            if index - start >= min_size:
                segments.append((start, index))
            start = None
    if start is not None and len(profile) - start >= min_size:
        segments.append((start, len(profile)))
    return segments


def crop_region(image: Image.Image, x: float, y: float, w: float, h: float) -> Image.Image:
    box = (
        max(0, int(x * image.width)),
        max(0, int(y * image.height)),
        min(image.width, int((x + w) * image.width)),
        min(image.height, int((y + h) * image.height)),
    )
    return image.crop(box)
