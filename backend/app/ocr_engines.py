"""Optional Cloud Vision provider."""

import ipaddress
import time
from html.parser import HTMLParser
from urllib.parse import urlparse

from app.ocr_types import OCRError, OCRLine, OCRResult
from app.page_images import png_bytes


def local_url(url):
    parsed = urlparse(url)
    host = parsed.hostname or ""
    allowed = host in {"localhost", "host.docker.internal"}
    try:
        address = ipaddress.ip_address(host)
        allowed |= address.is_loopback or address.is_private
    except ValueError:
        pass
    if not allowed or parsed.scheme not in {"http", "https"} or parsed.username or parsed.password:
        raise OCRError("local_engine_url_required")
    return url.rstrip("/")


def confidence(value):
    # Never reinterpret layout confidence or invent recognition confidence.
    return float(value) if type(value) in (int, float) and 0 <= value <= 1 else None


def bbox(value):
    if isinstance(value, list) and len(value) == 4 and all(type(v) in (int, float) for v in value):
        return value if value[2] > value[0] and value[3] > value[1] else None
    return None


class TextHTML(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)

    def handle_endtag(self, tag):
        if tag in {"p", "div", "tr", "br", "li"}:
            self.parts.append("\n")
        elif tag in {"td", "th"}:
            self.parts.append("\t")


def text_html(value):
    parser = TextHTML()
    parser.feed(value)
    return "".join(parser.parts).strip()


def gcv_result(response):
    annotation = response.full_text_annotation
    lines = []
    for page in annotation.pages:
        for block in page.blocks:
            for paragraph in block.paragraphs:
                words = []
                boxes = []
                scores = []

                def flush(words=words, boxes=boxes, scores=scores):
                    if words:
                        lines.append(
                            OCRLine(
                                " ".join(words),
                                [
                                    min(b[0] for b in boxes),
                                    min(b[1] for b in boxes),
                                    max(b[2] for b in boxes),
                                    max(b[3] for b in boxes),
                                ],
                                min(scores) if scores else None,
                            )
                        )
                        words.clear()
                        boxes.clear()
                        scores.clear()

                for word in paragraph.words:
                    text = "".join(symbol.text for symbol in word.symbols)
                    vertices = word.bounding_box.vertices
                    words.append(text)
                    boxes.append(
                        [
                            min(v.x for v in vertices),
                            min(v.y for v in vertices),
                            max(v.x for v in vertices),
                            max(v.y for v in vertices),
                        ]
                    )
                    scores.append(float(word.confidence))
                    if word.symbols and int(word.symbols[-1].property.detected_break.type_) in {
                        3,
                        5,
                    }:
                        flush()
                flush()
    return OCRResult("gcv", annotation.text, lines)


class GoogleVision:
    name = "gcv"
    cache_version = "gcv-document-bn-en-v1"

    def __init__(self, settings):
        self.settings = settings

    def extract(self, image):
        try:
            from google.api_core.exceptions import (
                DeadlineExceeded,
                ResourceExhausted,
                ServiceUnavailable,
            )
            from google.cloud import vision

            client = vision.ImageAnnotatorClient()
        except Exception:
            raise OCRError("gcv_not_configured") from None
        try:
            for attempt in range(self.settings.ocr_retries + 1):
                try:
                    response = client.document_text_detection(
                        image=vision.Image(content=png_bytes(image)),
                        image_context=vision.ImageContext(language_hints=["bn", "en"]),
                        timeout=min(self.settings.ocr_timeout, 90),
                        retry=None,
                    )
                    if response.error.code:
                        raise OCRError(
                            "gcv_quota" if response.error.code == 8 else "gcv_unavailable"
                        )
                    return gcv_result(response)
                except ResourceExhausted:
                    raise OCRError("gcv_quota") from None
                except ServiceUnavailable, DeadlineExceeded:
                    if attempt >= self.settings.ocr_retries:
                        raise OCRError("gcv_unavailable") from None
                    time.sleep(min(2**attempt, 4))
        except OCRError:
            raise
        except Exception:
            raise OCRError("gcv_unavailable") from None
        finally:
            client.transport.close()
