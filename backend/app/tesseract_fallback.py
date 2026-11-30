"""Local Sharp + Bangla Tesseract, invoked only after a Gemini service failure."""

import csv
import io
import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from app.ocr_types import OCRError, OCRLine, OCRResult

FALLBACK_ERRORS = {
    "gemini_not_configured",
    "gemini_auth_failed",
    "gemini_rate_limited",
    "gemini_model_unavailable",
    "gemini_overloaded",
    "gemini_timeout",
    "gemini_unavailable",
    "gemini_invalid_response",
    "gemini_incomplete_response",
}
SHARP_SCRIPT = Path("/opt/sharp/enhance.cjs")
if not SHARP_SCRIPT.is_file():
    SHARP_SCRIPT = Path(__file__).resolve().parents[1] / "sharp" / "enhance.cjs"


def ready():
    return bool(
        shutil.which("node")
        and shutil.which("tesseract")
        and SHARP_SCRIPT.is_file()
        and (SHARP_SCRIPT.parent / "node_modules" / "sharp").is_dir()
    )


def parse_tsv(text):
    groups = {}
    for row in csv.DictReader(io.StringIO(text), delimiter="\t", quoting=csv.QUOTE_NONE):
        if row.get("level") != "5" or not row.get("text", "").strip():
            continue
        key = tuple(row[k] for k in ("block_num", "par_num", "line_num"))
        groups.setdefault(key, []).append(row)
    lines = []
    for rows in groups.values():
        scores = [float(r["conf"]) / 100 for r in rows if float(r["conf"]) >= 0]
        x = min(int(r["left"]) for r in rows)
        y = min(int(r["top"]) for r in rows)
        right = max(int(r["left"]) + int(r["width"]) for r in rows)
        bottom = max(int(r["top"]) + int(r["height"]) for r in rows)
        lines.append(
            OCRLine(
                " ".join(r["text"] for r in rows),
                [x, y, right, bottom],
                sum(scores) / len(scores) if scores else None,
            )
        )
    return OCRResult("tesseract", "\n".join(line.text for line in lines), lines)


class SharpTesseract:
    name = "tesseract"
    cache_version = "sharp-0356-ben-eng-v1"

    def __init__(self, settings, psm=3):
        self.timeout = min(settings.ocr_timeout, 120)
        self.psm = psm
        self.cache_version = f"sharp-0356-ben-eng-psm{psm}-v1"

    def extract(self, image):
        with TemporaryDirectory(prefix="neerikkha-tesseract-") as folder:
            source, enhanced = Path(folder) / "input.png", Path(folder) / "enhanced.png"
            image.save(source)
            try:
                subprocess.run(
                    ["node", str(SHARP_SCRIPT), str(source), str(enhanced)],
                    check=True,
                    timeout=45,
                    capture_output=True,
                )
            except OSError, subprocess.SubprocessError:
                raise OCRError("image_enhancement_failed") from None
            try:
                result = subprocess.run(
                    [
                        "tesseract",
                        str(enhanced),
                        "stdout",
                        "-l",
                        "ben+eng",
                        "--psm",
                        str(self.psm),
                        "tsv",
                    ],
                    check=True,
                    timeout=self.timeout,
                    capture_output=True,
                    env={**os.environ, "OMP_THREAD_LIMIT": "1"},
                )
            except OSError, subprocess.SubprocessError:
                raise OCRError("tesseract_unavailable") from None
            return parse_tsv(result.stdout.decode("utf-8"))


def run(data, kind, settings, progress=None, reason="gemini_unavailable"):
    from app.multi_ocr import run as pipeline

    result = pipeline(
        data,
        kind,
        settings,
        progress,
        engines=[SharpTesseract(settings), SharpTesseract(settings, psm=6)],
    )
    result["fallback_reason"] = reason
    for page in result["pages"]:
        page["warnings"].append("tesseract_fallback")
    return result
