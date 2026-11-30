"""Gemini-first extraction with an explicitly gated local Tesseract fallback."""

import csv
import io
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageOps

from app.config import Settings


def parse_tsv(tsv: str, page: int) -> dict:
    lines = {}
    scores = []
    for row in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        if row.get("level") != "5" or not row.get("text", "").strip():
            continue
        group = tuple(row[k] for k in ("block_num", "par_num", "line_num"))
        lines.setdefault(group, []).append(row["text"])
        score = float(row["conf"])
        if score >= 0:
            scores.append(score)
    text = "\n".join(" ".join(words) for words in lines.values())
    confidence = round(sum(scores) / len(scores), 1) if scores else None
    return dict(
        page=page,
        text=text,
        confidence=confidence,
        warning="no_text" if not text else "low_confidence" if confidence < 70 else None,
    )


def extract(
    data: bytes, content_type: str, page_count: int, document_type: str = "document", progress=None
) -> dict:
    if not 1 <= page_count <= 10:
        raise ValueError("Invalid page count")
    settings = Settings()
    if settings.ocr_engine == "gemini":
        from app.gemini_fields import run
        from app.ocr_types import OCRError

        try:
            return run(data, document_type, settings, progress)
        except OCRError as error:
            from app.tesseract_fallback import FALLBACK_ERRORS
            from app.tesseract_fallback import run as fallback

            if not settings.tesseract_fallback or error.code not in FALLBACK_ERRORS:
                raise
            return fallback(data, document_type, settings, progress, reason=error.code)
    if settings.ocr_engine != "multi_ocr":
        from app.ocr_types import OCRError

        raise OCRError("ocr_not_configured")
    from app.multi_ocr import run

    return run(data, document_type, settings, progress)


def legacy_tesseract_extract(data, content_type, page_count, progress=None):
    """Offline utility only; not an application extraction fallback."""
    pages = []
    fallback_reason = None
    with TemporaryDirectory(prefix="neerikkha-ocr-") as folder:
        directory = Path(folder)
        source = directory / "source"
        source.write_bytes(data)
        for page in range(1, page_count + 1):
            image_path = directory / "page.png"
            if content_type == "application/pdf":
                subprocess.run(
                    [
                        "pdftoppm",
                        "-f",
                        str(page),
                        "-l",
                        str(page),
                        "-singlefile",
                        "-scale-to",
                        "3000",
                        "-png",
                        str(source),
                        str(directory / "page"),
                    ],
                    check=True,
                    timeout=45,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            else:
                with Image.open(source) as image:
                    image = ImageOps.exif_transpose(image)
                    image.thumbnail((3000, 3000))
                    ImageOps.autocontrast(image.convert("L")).save(image_path)
            if progress:
                progress(page, "tesseract")
            result = subprocess.run(
                ["tesseract", str(image_path), "stdout", "-l", "ben+eng", "--psm", "3", "tsv"],
                check=True,
                timeout=60,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env={**os.environ, "OMP_THREAD_LIMIT": "1"},
            )
            printed = parse_tsv(result.stdout.decode("utf-8"), page)
            printed["engine"] = "tesseract"
            printed["warnings"] = ["tesseract_fallback", fallback_reason] if fallback_reason else []
            pages.append(printed)
    return {"engine": "tesseract-ben-eng-v1", "pages": pages}
