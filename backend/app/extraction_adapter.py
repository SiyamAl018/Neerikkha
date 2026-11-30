"""Versioned bridge from seven public fields to existing comparison/review contracts."""

from copy import deepcopy

from app.field_extraction import LABELS
from app.land_parser import FIELDS, extraction_for

COMPARISON_KEYS = dict.fromkeys([*LABELS, "father_or_husband_name", "land_type"])


def extract_saved(result, kind, text=None, threshold=0.8):
    if result.get("engine") == "gemini-seven-v1" and text is None:
        from app.gemini_fields import saved_extraction

        return saved_extraction(result, kind)
    if result.get("engine") == "multi-ocr-v1":
        return extraction_for(result, kind, text, threshold)
    # Saved results from earlier readers must use the same public schema too.
    # Reparse stored text locally; never call the historical cloud reader.
    converted = deepcopy(result)
    for page in converted.get("pages", []):
        if not page.get("readings"):
            page["readings"] = [
                {
                    "engine": result.get("engine", "legacy"),
                    "text": page.get("text", ""),
                    "lines": page.get("lines", []),
                }
            ]
    return extraction_for(converted, kind, text, threshold)


def comparison_input(documents):
    groups = {}
    aliases = {"plot_number": "dag_number", "area": "land_area"}
    blocked_kinds = {
        d["document_type"] for d in documents if d.get("classification", {}).get("needs_review")
    }
    for document in documents:
        if document["document_type"] in blocked_kinds:
            continue
        doc = deepcopy(document)
        fields = doc["extraction"]["fields"]
        review = doc.get("field_review")
        current = bool(review) and review["source_version"] == doc["extraction"]["version"]
        if "dag_number" in fields:
            doc["comparison_schema"] = "land-seven-v1"
            mapped = {}
            for key in COMPARISON_KEYS:
                public = aliases.get(key, key)
                original = fields.get(
                    public, doc["extraction"].get("context_fields", {}).get(key, {})
                )
                value = (
                    review["values"].get(public, "")
                    if current and public in FIELDS
                    else original.get("value")
                )
                # Unreviewed disagreement must not produce a definitive cross-document match.
                if (not current or public not in FIELDS) and original.get("needs_review"):
                    value = ""
                mapped[key] = {"value": value or ""}
            doc["extraction"]["fields"] = mapped
            if current:
                doc["field_review"]["values"] = {k: f["value"] for k, f in mapped.items()}
        groups.setdefault(doc["document_type"], []).append(doc)
    output = []
    for kind, members in groups.items():
        if len(members) == 1:
            output.append(members[0])
            continue
        fields = {}
        all_reviewed = all(
            d.get("field_review")
            and d["field_review"]["source_version"] == d["extraction"]["version"]
            for d in members
        )
        for key in COMPARISON_KEYS:
            values = {
                (
                    (
                        d["field_review"]["values"].get(key, "")
                        if all_reviewed
                        else d["extraction"]["fields"].get(key, {}).get("value", "")
                    )
                    or ""
                )
                for d in members
            }
            values.discard("")
            # Multiple independent documents are not presumed to describe one parcel total.
            fields[key] = {"value": next(iter(values)) if len(values) == 1 else ""}
        output.append(
            {
                "document_type": kind,
                "comparison_schema": "land-seven-v1"
                if any(d.get("comparison_schema") == "land-seven-v1" for d in members)
                else "legacy",
                "extraction": {"version": "aggregate", "fields": fields},
                "field_review": {
                    "source_version": "aggregate",
                    "values": {k: f["value"] for k, f in fields.items()},
                }
                if all_reviewed
                else None,
            }
        )
    return output
