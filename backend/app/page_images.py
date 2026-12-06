"""Bounded decoding and light preprocessing. Originals remain in encrypted storage."""

import io
import math
from dataclasses import dataclass

from PIL import Image, ImageFilter, ImageOps, ImageStat

from app.file_validation import MAX_PIXELS, InvalidFile, validate_file


@dataclass
class PageImage:
    page: int
    original: Image.Image
    image: Image.Image
    rotation: float


def preprocess(original: Image.Image) -> tuple[Image.Image, float]:
    gray = ImageOps.autocontrast(original.convert("L"), cutoff=0.5)
    gray = gray.filter(ImageFilter.MedianFilter(3))
    # Conservative projection-profile deskew: small rotations only, sufficient evidence.
    small = gray.copy()
    small.thumbnail((600, 600))
    ink = small.point(lambda v: 255 if v < 140 else 0)

    def score(angle):
        rotated = ink.rotate(angle, fillcolor=0)
        rows = rotated.resize((1, rotated.height), Image.Resampling.BOX)
        values = list(rows.get_flattened_data())
        return sum((b - a) ** 2 for a, b in zip(values, values[1:], strict=False))

    baseline = score(0)
    angle = max((-3, -2, -1, 0, 1, 2, 3), key=score)
    if baseline <= 0 or score(angle) < baseline * 1.2 or ImageStat.Stat(ink).mean[0] < 1:
        angle = 0
    return gray.rotate(angle, resample=Image.Resampling.BICUBIC, fillcolor=255).convert(
        "RGB"
    ), angle


def pages_from_bytes(data: bytes, only_page: int | None = None):
    valid = validate_file(data)
    if only_page is not None and not 1 <= only_page <= valid.pages:
        raise InvalidFile("page_limit")
    numbers = [only_page] if only_page else range(1, valid.pages + 1)
    if valid.content_type == "application/pdf":
        from pdf2image import convert_from_bytes
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        for number in numbers:
            box = reader.pages[number - 1].mediabox
            if (
                math.ceil(float(box.width) * 300 / 72) * math.ceil(float(box.height) * 300 / 72)
                > MAX_PIXELS
            ):
                raise InvalidFile("image_dimensions")
            original = convert_from_bytes(
                data,
                dpi=300,
                first_page=number,
                last_page=number,
                thread_count=1,
                timeout=60,
                fmt="png",
            )[0].convert("RGB")
            processed, angle = preprocess(original)
            yield PageImage(number, original, processed, angle)
    else:
        with Image.open(io.BytesIO(data)) as source:
            for number in numbers:
                source.seek(number - 1)
                original = ImageOps.exif_transpose(source.copy()).convert("RGB")
                processed, angle = preprocess(original)
                yield PageImage(number, original, processed, angle)


def png_bytes(image):
    stream = io.BytesIO()
    image.save(stream, format="PNG")
    return stream.getvalue()
