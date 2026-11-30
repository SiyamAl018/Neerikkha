"""Explicit evaluation CLI; prints private per-field results only at the user's request."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.file_validation import InvalidFile, validate_file
from app.ocr_engine import extract
from app.ocr_types import OCRError


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Run the configured reader; Gemini sends files to Google. "
            "Output contains personal data."
        )
    )
    parser.add_argument("folder", type=Path)
    parser.add_argument(
        "--type",
        choices=["deed", "khatian", "mutation"],
        default="khatian",
        help="Provisional type, used only until OCR classification is confirmed",
    )
    args = parser.parse_args()
    failures = 0
    for path in sorted(args.folder.iterdir()):
        if not path.is_file() or path.suffix.lower() not in {
            ".pdf",
            ".png",
            ".jpg",
            ".jpeg",
            ".tiff",
            ".tif",
            ".webp",
            ".bmp",
        }:
            continue
        try:
            data = path.read_bytes()
            valid = validate_file(data)
            result = extract(data, valid.content_type, valid.pages, args.type)
            print(
                json.dumps(
                    {
                        "file": path.name,
                        "classification": result["classification"],
                        "fields": result["field_data"]["fields"],
                    },
                    ensure_ascii=False,
                )
            )
        except (OCRError, InvalidFile) as exc:
            failures += 1
            print(json.dumps({"file": path.name, "error": str(exc)}, ensure_ascii=False))
    return bool(failures)


if __name__ == "__main__":
    raise SystemExit(main())
