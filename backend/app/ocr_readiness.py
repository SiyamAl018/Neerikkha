"""Configuration readiness only; no cloud requests."""

import os
from pathlib import Path


def engine_status(settings):
    if settings.ocr_engine == "gemini":
        from app.gemini_fields import api_key
        from app.tesseract_fallback import ready

        status = {"gemini": "configured" if api_key(settings) else "not_configured"}
        if settings.tesseract_fallback:
            status["tesseract"] = "ready" if ready() else "not_configured"
        return status
    status = {"gcv": "disabled"}
    if settings.enable_gcv:
        credentials = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")
        status["gcv"] = (
            "configured" if not credentials or Path(credentials).is_file() else "not_configured"
        )
    return status


def available(status):
    return any(value in {"ready", "configured"} for value in status.values())
