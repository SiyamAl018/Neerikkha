"""Provider-neutral OCR contract. Coordinates are page-image pixels; scores are 0..1."""

from dataclasses import asdict, dataclass, field
from typing import Protocol

from PIL import Image


class OCRError(Exception):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


@dataclass
class OCRLine:
    text: str
    bbox: list[float] | None = None
    confidence: float | None = None


@dataclass
class OCRResult:
    engine: str
    text: str
    lines: list[OCRLine] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self):
        return asdict(self)


class OCREngine(Protocol):
    name: str
    cache_version: str

    def extract(self, image: Image.Image) -> OCRResult: ...
