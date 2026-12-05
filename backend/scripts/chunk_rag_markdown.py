"""Offline heading-based Markdown chunk export; never calls models or modifies sources."""

import argparse
import hashlib
import json
import re
from pathlib import Path

HEADING = re.compile(r"^ {0,3}(#{1,6})\s+(.+?)\s*$")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def chunk_document(path):
    original_bytes = path.read_bytes()
    text = original_bytes.decode("utf-8-sig")
    lines = text.splitlines(keepends=True)
    headings = []
    fence = None
    for index, line in enumerate(lines):
        match = FENCE.match(line)
        if match:
            marker = match[1]
            if fence is None:
                fence = marker
            elif marker[0] == fence[0] and len(marker) >= len(fence):
                fence = None
            continue
        if fence:
            continue
        match = HEADING.match(line)
        if match:
            title = re.sub(r"\s+#+\s*$", "", match[2])
            headings.append((index, len(match[1]), title))
    title = headings[0][2] if headings else path.stem
    source_hash = hashlib.sha256(original_bytes).hexdigest()
    boundaries = headings.copy()
    if not boundaries or boundaries[0][0] > 0:
        boundaries.insert(0, (0, 0, title))
    stack, chunks, segments = [], [], []
    for position, (start, level, heading) in enumerate(boundaries):
        end = boundaries[position + 1][0] if position + 1 < len(boundaries) else len(lines)
        section = "".join(lines[start:end])
        segments.append(section)
        while stack and stack[-1][0] >= level:
            stack.pop()
        heading_path = [item[1] for item in stack] + [heading]
        body = "".join(lines[start + (1 if level else 0) : end]).strip()
        ancestors = [{"title": item[1], "text": item[2]} for item in stack if item[2]]
        stack.append((level, heading, body))
        if not body:
            continue
        chunk_id = digest(f"heading-v1:{path.name}:{source_hash}:{start}:{end}")
        chunks.append(
            {
                "id": chunk_id,
                "document_id": digest(path.name),
                "source_file": path.name,
                "source_sha256": source_hash,
                "document_title": title,
                "section_title": heading,
                "heading_level": level,
                "heading_path": heading_path,
                "line_start": start + 1,
                "line_end": end,
                "text": section.strip(),
                "body": body,
                "ancestor_context": ancestors,
                "embedding_text": f"{title}\n{' > '.join(heading_path)}\n\n{body}",
                "character_count": len(section.strip()),
                "source_type": "reference_guide",
                "verification_status": "unverified",
                "source_url": None,
                "language": "bn",
                "jurisdiction": "Bangladesh",
                "chunking_version": "heading-v1",
            }
        )
    # Every original line belongs to exactly one heading section, including heading-only nodes.
    assert "".join(segments) == text, f"Lost source content: {path.name}"
    return chunks, {
        "source_file": path.name,
        "source_sha256": source_hash,
        "headings": len(headings),
        "chunks": len(chunks),
        "lines": len(lines),
        "source_coverage_verified": True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    paths = sorted(args.source.glob("*.md"))
    if not paths:
        parser.error("No Markdown files found")
    if args.output.resolve() == args.source.resolve():
        parser.error("Output must be separate from source")
    args.output.mkdir(parents=True, exist_ok=True)
    all_chunks, documents = [], []
    for path in paths:
        chunks, report = chunk_document(path)
        all_chunks.extend(chunks)
        documents.append(report)
        (args.output / f"{path.stem}.chunks.jsonl").write_text(
            "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in chunks), encoding="utf-8"
        )
    assert len({c["id"] for c in all_chunks}) == len(all_chunks)
    (args.output / "chunks.jsonl").write_text(
        "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in all_chunks), encoding="utf-8"
    )
    manifest = {
        "chunking": "one chunk per nonempty titled section; no size-based splitting",
        "documents": documents,
        "total_chunks": len(all_chunks),
        "max_chunk_characters": max(c["character_count"] for c in all_chunks),
        "embedding_status": "not_started",
        "indexing_status": "not_started",
        "note": "Use combined chunks.jsonl OR per-document exports, not both. "
        "Legal assertions and external citations have not been verified.",
    }
    (args.output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(manifest, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
