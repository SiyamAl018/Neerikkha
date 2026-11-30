"""Deterministic document-specific anchor/layout rules. No model calls or guessed values."""

import hashlib
import json
import re
import unicodedata
from difflib import get_close_matches

FIELDS = {
    "owner_name": "মালিকের নাম",
    "father_or_husband_name": "পিতা বা স্বামীর নাম",
    "mouza": "মৌজা",
    "jl_number": "জে.এল. নাম্বার",
    "dag_number": "দাগ নাম্বার",
    "land_area": "জমির পরিমাণ",
    "land_type": "জমির ধরণ",
}
NUMERIC = {"jl_number", "dag_number", "land_area"}
RULES = {
    "mouza": r"মৌজা(?:র\s*নাম)?|mouza(?:\s*name)?",
    "jl_number": r"জে\s*[.।]?\s*এল\s*[.।]?|জেএল|j\s*\.?\s*l\.?",
    "dag_number": r"বর্তমান\s*দাগ|দাগ(?:/প্লট)?|dag|plot",
    "land_area": r"মোট\s*জমি(?:র\s*পরিমাণ)?|জমির\s*পরিমাণ|হস্তান্তরিত\s*জমি|land\s*area|total\s*area",
    "land_type": r"জমির\s*(?:শ্রেণি|শ্রেণী|ধরন|ধরণ)|ভূমির\s*(?:শ্রেণি|শ্রেণী)|land\s*(?:class|type)",
    "father_or_husband_name": (
        r"পিতা(?:র\s*নাম)?|স্বামী(?:র\s*নাম)?|father(?:'s)?(?:\s*name)?|"
        r"husband(?:'s)?(?:\s*name)?"
    ),
    "survey_type": r"জরিপ(?:ের\s*ধরন)?|survey(?:\s*type)?",
    "khatian_number": r"খতিয়ান|খতিয়ান|khatian",
}
OWNERS = {
    "deed": (
        r"ক্রেতা(?:র\s*নাম)?|দলিল\s*গ্রহীতা(?:র\s*নাম)?|গ্রহীতা(?:র\s*নাম)?|"
        r"খরিদদার(?:ের\s*নাম)?|buyer(?:\s*name)?|deed\s*taker"
    ),
    "khatian": r"মালিক(?:ের\s*নাম)?|রেকর্ডীয়\s*মালিক|owner(?:\s*name)?",
    "mutation": r"নামজারিকৃত\s*মালিক(?:ের\s*নাম)?|মালিক(?:ের\s*নাম)?|owner(?:\s*name)?",
}
PARTY_BOUNDARY = re.compile(r"বিক্রেতা|দাতা|সাক্ষী|seller|witness|buyer|ক্রেতা|গ্রহীতা|খরিদদার|মালিক", re.I)
UNITS = r"শতক|শতাংশ|ডেসিমেল|কাঠা|বিঘা|একর|অযুতাংশ|বর্গফুট|decimals?|acres?|katha|bigha|sq\.?\s*ft"


def norm(value):
    return " ".join(
        unicodedata.normalize("NFC", value)
        .translate(str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789"))
        .casefold()
        .split()
    )


def classify(text, selected=None):
    text = norm(text)
    markers = {
        "deed": ("দলিল", "ক্রেতা", "বিক্রেতা", "গ্রহীতা", "sale deed"),
        "mutation": ("নামজারি", "জমাখারিজ", "mutation", "ডিসিআর"),
        "khatian": ("খতিয়ান", "খতিয়ান", "রেকর্ড অব রাইটস", "khatian"),
    }
    scores = {kind: sum(marker in text for marker in words) for kind, words in markers.items()}
    ranking = sorted(scores, key=scores.get, reverse=True)
    best = ranking[0]
    certain = scores[best] >= 2 and scores[best] > scores[ranking[1]]
    return {
        "document_type": best if scores[best] else None,
        "scores": scores,
        "needs_review": not certain or (selected is not None and best != selected),
    }


def empty_field():
    return {
        "value": None,
        "normalized_value": None,
        "raw_text": None,
        "confidence": None,
        "source_engine": None,
        "page": None,
        "bbox": None,
        "needs_review": True,
        "alternatives": [],
        "status": "missing",
        "candidates": [],
    }


def validated(key, value):
    value = value.strip(" :：-–।\t")
    value = re.sub(r"^(?:নং|নম্বর|নাম্বার|number|no\.?)\s*[:：.-]?\s*", "", value, flags=re.I)
    if not value or len(value) > 500:
        return None
    normalized = norm(value)
    unit = None
    if key in {"jl_number", "dag_number", "khatian_number"}:
        if not re.fullmatch(r"\d+(?:\s*(?:[,;/]|ও|এবং|and)\s*\d+)*", normalized):
            return None
        numbers = re.findall(r"\d+", normalized)
        if key == "jl_number" and len(numbers) != 1:
            return None
        normalized = "; ".join(dict.fromkeys(numbers))
    elif key == "land_area":
        from app.field_extraction import field_identity
        normalized = field_identity("area", value)
        match = re.fullmatch(rf"(\d+(?:\.\d+)?)\s*({UNITS})", normalized)
        if not match:
            return None
        unit = match[2]
        normalized = f"{match[1]} {unit}"
    elif key == "survey_type":
        compact = re.sub(r"[\s.,]", "", normalized)
        normalized = {"সিএস": "cs", "এসএ": "sa", "আরএস": "rs", "বিএস": "bs"}.get(compact, compact)
        if normalized not in {"cs", "sa", "rs", "bs"}:
            return None
    elif not any(c.isalpha() for c in value) or re.search(r"\d", normalized):
        return None
    return value, normalized, unit


def parse_fields(result, kind, page=1, threshold=0.8, gazetteer=None):
    rules = {**RULES, "owner_name": OWNERS.get(kind, OWNERS["khatian"])}
    patterns = {
        key: re.compile(r"(?:^|[|;\t])\s*(?:" + pattern + r")\s*", re.I)
        for key, pattern in rules.items()
    }
    # Blocks may contain several lines; don't pretend a block bbox is a precise cell bbox.
    lines = []
    for line in result.get("lines") or [{"text": t} for t in result.get("text", "").splitlines()]:
        for text in line["text"].splitlines():
            # Split an explicit second label into its own rule input; preserve raw evidence.
            text = re.sub(r"\s+(?=(?:পিতা|স্বামী|father|husband)\s*[:：])", "\n", text, flags=re.I)
            if "\n" in text:
                lines.extend({**line, "text": part} for part in text.splitlines())
                continue
            lines.append({**line, "text": unicodedata.normalize("NFC", text)})
    fields = {key: empty_field() for key in rules}
    owner_index = None
    all_anchors = re.compile("|".join("(?:" + p + ")" for p in rules.values()), re.I)
    for index, line in enumerate(lines):
        if PARTY_BOUNDARY.search(line["text"]):
            owner_index = index if patterns["owner_name"].search(line["text"]) else None
        for key, pattern in patterns.items():
            match = pattern.search(line["text"])
            if not match:
                continue
            if key == "father_or_husband_name" and (owner_index is None or index - owner_index > 5):
                continue
            # Ignore old plot columns and narrative references.
            if re.search(r"সাবেক|পূর্বের|old\s+plot|previous", line["text"], re.I):
                continue
            tail = line["text"][match.end() :]
            next_label = all_anchors.search(tail)
            if next_label:
                tail = tail[: next_label.start()]
            candidates = [(tail, line, 1.0)]
            if not tail.strip(" :：-নং."):
                box = line.get("bbox")
                for other in lines[index + 1 :]:
                    if all_anchors.search(other["text"]):
                        continue
                    b = other.get("bbox")
                    if box and b:
                        h = max(10, box[3] - box[1])
                        right = b[0] >= box[2] and b[0] - box[2] < 8 * h and abs(b[1] - box[1]) < h
                        below = 0 <= b[1] - box[3] < 4 * h and b[0] < box[2] and b[2] > box[0]
                        if right or below:
                            candidates.append((other["text"], other, 0.85))
                    elif other is lines[min(index + 1, len(lines) - 1)]:
                        candidates.append((other["text"], other, 0.7))
                candidates = candidates[:2]  # nearest reading-order cell, never distant narrative
            for text, source, penalty in candidates:
                parsed = validated(key, text)
                if parsed is None:
                    continue
                value, normal, unit = parsed
                score = source.get("confidence")
                score = score * penalty if isinstance(score, (int, float)) else None
                candidate = {
                    "value": value,
                    "normalized_value": normal,
                    "raw_text": line["text"]
                    if source is line
                    else line["text"] + " → " + source["text"],
                    "confidence": score,
                    "source_engine": result["engine"],
                    "page": page,
                    "bbox": source.get("bbox"),
                    "unit": unit,
                    "needs_review": score is None or score < threshold,
                }
                if key == "mouza" and gazetteer:
                    matches = get_close_matches(
                        normal, [norm(v) for v in gazetteer], n=3, cutoff=0.8
                    )
                    candidate["gazetteer_matches"] = matches
                    candidate["needs_review"] |= normal not in matches
                fields[key]["candidates"].append(candidate)
    return merge_fields([fields], threshold)


def merge_fields(readings, threshold=0.8):
    output = {}
    for key in dict.fromkeys(k for reading in readings for k in reading):
        candidates = [c for reading in readings for c in reading.get(key, {}).get("candidates", [])]
        field = empty_field()
        if candidates:
            best = max(
                candidates, key=lambda c: c["confidence"] if c.get("confidence") is not None else -1
            )
            distinct = {c["normalized_value"] for c in candidates}
            field.update(best)
            field["needs_review"] = (
                best.get("needs_review", False)
                or len(distinct) > 1
                or best["confidence"] is None
                or best["confidence"] < threshold
            )
            field["alternatives"] = [
                c for c in candidates if c["normalized_value"] != best["normalized_value"]
            ]
            field["status"] = "conflict" if len(distinct) > 1 else "suggested"
        field["candidates"] = candidates
        output[key] = field
    return output


def required_fallback(fields, threshold):
    return [
        key
        for key in FIELDS
        if fields.get(key, {}).get("value") is None
        or fields[key].get("confidence") is None
        or fields[key]["confidence"] < threshold
        or fields[key].get("alternatives")
    ]


def extraction_for(result, kind, reviewed_text=None, threshold=0.8):
    readings = (
        [parse_fields({"engine": "manual", "text": reviewed_text}, kind, None, threshold)]
        if reviewed_text is not None
        else [
            parse_fields(reading, kind, page["page"], threshold)
            for page in result["pages"]
            for reading in page.get("readings", [])
        ]
    )
    merged = merge_fields(readings, threshold)
    version = hashlib.sha256(
        json.dumps([result, kind, reviewed_text], sort_keys=True).encode()
    ).hexdigest()
    return {
        "version": version,
        "source": "reviewed_text" if reviewed_text is not None else "multi_ocr",
        "fields": {k: merged.get(k, empty_field()) for k in FIELDS},
        "context_fields": {
            k: merged.get(k, empty_field()) for k in ("survey_type", "khatian_number")
        },
    }
