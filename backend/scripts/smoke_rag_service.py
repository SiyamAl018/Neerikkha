"""Live checks with reference guides and synthetic questions, never private case data."""

import argparse
import json
from pathlib import Path

from app.config import Settings
from app.rag_service import answer_question, generate, search, validate_answer

root = Path(__file__).resolve().parents[2]
parser = argparse.ArgumentParser()
parser.add_argument(
    "mode", choices=["connection", "generation", "answer", "followup", "unsupported"]
)
args = parser.parse_args()
settings = Settings(
    rag_key_file=str(root / ".secrets/gemini-rag-key.txt"),
    rag_supabase_key_file=str(root / ".secrets/supabase-rag-key.txt"),
)
question = "নামজারির জন্য কী কী কাগজপত্র প্রয়োজন?"
if args.mode == "connection":
    stored = root / "ml/rag/embeddings/gemini-001-768/embedded_chunks.jsonl"
    row = json.loads(stored.read_text(encoding="utf-8").splitlines()[0])
    found = search(json.loads(row["embedding"]), settings)
    assert found and found[0]["id"] == row["id"]
    print(json.dumps({"connection": "verified", "results": len(found), "self_match": True}))
elif args.mode == "generation":
    chunks = [
        json.loads(line)
        for line in (root / "ml/rag/chunks/titlewise-v1/chunks.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    c = next(
        c
        for c in chunks
        if c["id"] == "5f66488c83a190423f4792d63f7429964a3afc947babb4809a9503bc17506530"
    )
    sources = [{"id": c["id"], "content": c["text"], "metadata": c}]
    result = validate_answer(generate(question, None, [], sources, settings), sources)
    assert result["status"] == "answered"
    print(
        json.dumps(
            {
                "generation": result["status"],
                "paragraphs": len(result["paragraphs"]),
                "citations": len(result["sources"]),
            }
        )
    )
else:
    kwargs = {}
    if args.mode == "followup":
        question = "এর জন্য কী কী কাগজ লাগবে?"
        kwargs["history"] = [{"role": "user", "content": "আমি নামজারি করতে চাই।"}]
    if args.mode == "unsupported":
        question = "মঙ্গল গ্রহে যাওয়ার রকেটের ইঞ্জিন কীভাবে বানাব?"
    result = answer_question(question, settings, **kwargs)
    assert result["status"] == (
        "insufficient_evidence" if args.mode == "unsupported" else "answered"
    )
    print(
        json.dumps(
            {"test": args.mode, "status": result["status"], "citations": len(result["sources"])}
        )
    )
