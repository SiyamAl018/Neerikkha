"""Field-driven local-first OCR. Only GCV can transmit pages to a cloud service."""

from pathlib import Path

from app.land_parser import classify, extraction_for, merge_fields, parse_fields, required_fallback
from app.ocr_cache import OCRCache
from app.ocr_engines import GoogleVision
from app.ocr_types import OCRError
from app.page_images import pages_from_bytes


def configured(settings):
    return settings.enable_gcv


def run(data, kind, settings, progress=None, engines=None, cache=None):
    if engines is None:
        engines = [
            engine(settings)
            for enabled, engine in (
                (settings.enable_gcv, GoogleVision),
            )
            if enabled
        ]
    if not engines:
        raise OCRError("ocr_not_configured")
    if cache is None and settings.ocr_cache_dir:
        cache = OCRCache(settings.ocr_cache_dir, Path(settings.encryption_key_file).read_bytes())
    pages = []
    for image in pages_from_bytes(data):
        readings, parsed, errors, attempts = [], [], [], []
        fields = {}
        for engine in engines:
            requested = required_fallback(fields, settings.ocr_confidence_threshold)
            if readings and not requested:
                break
            if progress:
                progress(image.page, engine.name)
            key = OCRCache.identity(image.image, engine)
            try:
                reading = cache.get(key) if cache else None
                hit = reading is not None
                if reading is None:
                    reading = engine.extract(image.image).to_dict()
                    if cache:
                        cache.put(key, reading)
                readings.append(reading)
                detected = classify("\n".join(r["text"] for r in readings), kind)
                parse_kind = kind if detected["needs_review"] else detected["document_type"]
                # Reparse all readings consistently if classification becomes clearer.
                parsed = [
                    parse_fields(r, parse_kind, image.page, settings.ocr_confidence_threshold)
                    for r in readings
                ]
                fields = merge_fields(parsed, settings.ocr_confidence_threshold)
                attempts.append(
                    {
                        "engine": engine.name,
                        "cache_hit": hit,
                        "fields_requested": requested,
                        "status": "ok",
                    }
                )
            except OCRError as error:
                errors.append(error.code)
                attempts.append(
                    {"engine": engine.name, "status": error.code, "fields_requested": requested}
                )
        pages.append(
            {
                "page": image.page,
                "text": readings[-1]["text"] if readings else "",
                "engine": "multi_ocr",
                "readings": readings,
                "confidence": None,
                "warning": "review_required"
                if required_fallback(fields, settings.ocr_confidence_threshold)
                else None,
                "warnings": errors,
                "attempts": attempts,
                "rotation": image.rotation,
                "image_size": list(image.image.size),
            }
        )
    if not any(p["readings"] for p in pages):
        raise OCRError("ocr_engines_unavailable")
    result = {
        "engine": "multi-ocr-v1",
        "pages": pages,
        "classification": classify(
            "\n".join(r["text"] for p in pages for r in p["readings"]), kind
        ),
    }
    result["field_data"] = extraction_for(result, kind, threshold=settings.ocr_confidence_threshold)
    return result
