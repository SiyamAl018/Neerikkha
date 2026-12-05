"""Prepare three Bangla retrieval probes using the same dedicated embedding model."""

import json
from pathlib import Path

from app.rag_embeddings import embed

root = Path(__file__).resolve().parents[2]
folder = root / "ml/rag/embeddings/gemini-001-768"
report = json.loads((folder / "report.json").read_text())
questions = [
    "দলিলে ক্রেতার নাম কোথায় পাওয়া যায়?",
    "নামজারি করার জন্য কী কী কাগজপত্র প্রয়োজন?",
    "দলিল ও খতিয়ানে জমির পরিমাণ আলাদা হলে কী করব?",
]
vectors = embed(questions, root / ".secrets/gemini-rag-key.txt", query=True)
for i, vector in enumerate(vectors):
    sql = (
        "SELECT id,metadata->>'source_file' AS source,"
        "metadata->>'section_title' AS title,similarity "
    )
    sql += f"FROM public.match_rag_chunks('{json.dumps(vector)}'::extensions.vector,"
    sql += "'" + report["collection"].replace("'", "''") + "',3);"
    (folder / f"query-{i}.sql").write_text(sql, encoding="utf-8")
print("Prepared 3 Bangla retrieval probes")
