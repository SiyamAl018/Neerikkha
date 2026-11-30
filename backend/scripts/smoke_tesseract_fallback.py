"""Synthetic-only runtime check; no key, uploaded documents or cloud calls."""

import io
import sys
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageFont

from app.config import Settings
from app.ocr_engine import extract
from app.ocr_types import OCRError

font = ImageFont.truetype(sys.argv[1], 48)
lines = [
    "খতিয়ান",
    "মালিকের নাম: রহিম",
    "পিতা: করিম",
    "মৌজা: আমতলী",
    "জে.এল: ১২",
    "দাগ: ১২৩",
    "জমির পরিমাণ: ৮ শতক",
    "জমির শ্রেণি: নাল",
]
image = Image.new("RGB", (1800, 1100), "white")
draw = ImageDraw.Draw(image)
for index, line in enumerate(lines):
    draw.text((80, 80 + index * 110), line, font=font, fill="black")
data = io.BytesIO()
image.save(data, format="PNG")
settings = Settings(ocr_cache_dir="", tesseract_fallback=True)
with (
    patch("app.ocr_engine.Settings", return_value=settings),
    patch("app.gemini_fields.run", side_effect=OCRError("gemini_unavailable")),
):
    result = extract(data.getvalue(), "image/png", 1, "khatian")
assert result["fallback_reason"] == "gemini_unavailable"
fields = result["field_data"]["fields"]
if "--debug-synthetic" in sys.argv:
    print(result["pages"][0]["text"])
assert len(fields) == 7
assert result["pages"][0]["readings"][0]["engine"] == "tesseract"
assert any("\u0980" <= char <= "\u09ff" for char in result["pages"][0]["text"])
print(
    {
        "bangla_text_read": True,
        "fields_found": sum(bool(f["value"]) for f in fields.values()),
        "field_presence": {key: bool(field["value"]) for key, field in fields.items()},
    }
)
