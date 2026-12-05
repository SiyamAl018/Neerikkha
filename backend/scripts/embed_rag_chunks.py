"""Resumable Gemini embedding and Supabase SQL export. No secrets in outputs."""

import argparse
import hashlib
import json
import time
from pathlib import Path

from app.rag_embeddings import DIMENSIONS, MODEL, embed, normalize


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chunks", type=Path, required=True)
    parser.add_argument("--key-file", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    chunks = [json.loads(line) for line in args.chunks.read_text(encoding="utf-8").splitlines()]
    assert len({c["id"] for c in chunks}) == len(chunks)
    args.output.mkdir(parents=True, exist_ok=True)
    cache = args.output / "checkpoint.json"
    saved = json.loads(cache.read_text()) if cache.exists() else {}
    for start in range(0, len(chunks), 8):
        batch = chunks[start : start + 8]
        missing = []
        for c in batch:
            fingerprint = hashlib.sha256(
                (MODEL + str(DIMENSIONS) + c["embedding_text"]).encode()
            ).hexdigest()
            c["embedding_fingerprint"] = fingerprint
            if fingerprint not in saved:
                missing.append(c)
        if missing:
            vectors = embed([c["embedding_text"] for c in missing], args.key_file)
            for c, vector in zip(missing, vectors, strict=True):
                saved[c["embedding_fingerprint"]] = vector
            temporary = cache.with_suffix(".tmp")
            temporary.write_text(json.dumps(saved), encoding="utf-8")
            temporary.replace(cache)
            time.sleep(10)  # Pace free-tier requests; completed batches are checkpointed.
        print(f"Embedded {min(start + 8, len(chunks))}/{len(chunks)}", flush=True)
    collection = "titlewise-v1-" + hashlib.sha256(args.chunks.read_bytes()).hexdigest()[:12]
    rows = []
    for c in chunks:
        vector = normalize(saved[c["embedding_fingerprint"]])
        rows.append(
            {
                "id": c["id"],
                "collection": collection,
                "content": c["text"],
                "embedding_text": c["embedding_text"],
                "embedding_model": MODEL,
                "metadata": {k: v for k, v in c.items() if k not in {"text", "embedding_text"}},
                "embedding": json.dumps(vector),
            }
        )
    (args.output / "embedded_chunks.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8"
    )
    for start in range(0, len(rows), 8):
        payload = json.dumps(rows[start : start + 8], ensure_ascii=True).replace("'", "''")
        sql = (
            "INSERT INTO public.rag_chunks(id,collection,content,embedding_text,"
            "embedding_model,metadata,embedding) SELECT id,collection,content,embedding_text,"
            "embedding_model,metadata,embedding::extensions.vector "
            f"FROM jsonb_to_recordset('{payload}'::jsonb) AS x(id text,collection text,"
            "content text,embedding_text text,embedding_model text,metadata jsonb,embedding text) "
            "ON CONFLICT (collection,id) DO UPDATE SET content=excluded.content,"
            "embedding_text=excluded.embedding_text,embedding_model=excluded.embedding_model,"
            "metadata=excluded.metadata,embedding=excluded.embedding;"
        )
        (args.output / f"upload-{start // 8:03}.sql").write_text(sql, encoding="utf-8")
    report = {
        "count": len(rows),
        "model": MODEL,
        "dimensions": DIMENSIONS,
        "collection": collection,
        "embedding_status": "complete",
        "supabase_status": "pending",
    }
    (args.output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
