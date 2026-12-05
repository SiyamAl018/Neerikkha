"""Dedicated RAG embeddings; never reads the document-extraction API key."""

import math
import time
from pathlib import Path

import httpx

MODEL = "gemini-embedding-001"
DIMENSIONS = 768


def normalize(values):
    if len(values) != DIMENSIONS or not all(math.isfinite(v) for v in values):
        raise ValueError("Invalid embedding dimensions or non-finite values")
    length = math.sqrt(sum(v * v for v in values))
    if length == 0:
        raise ValueError("Zero embedding")
    return [v / length for v in values]


def embed(texts, key_file, *, query=False, client=None):
    key = Path(key_file).read_text(encoding="utf-8-sig").strip()
    if not key:
        raise RuntimeError("RAG key file is empty")
    requests = [
        {
            "model": f"models/{MODEL}",
            "content": {"parts": [{"text": text}]},
            "taskType": "RETRIEVAL_QUERY" if query else "RETRIEVAL_DOCUMENT",
            "outputDimensionality": DIMENSIONS,
        }
        for text in texts
    ]
    owned = client is None
    client = client or httpx.Client(timeout=90, follow_redirects=False, trust_env=False)
    try:
        for attempt in range(4):
            try:
                response = client.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:batchEmbedContents",
                    headers={"x-goog-api-key": key},
                    json={"requests": requests},
                )
            except httpx.TransportError:
                if attempt == 3:
                    raise RuntimeError("Embedding network request failed") from None
                time.sleep(2**attempt)
                continue
            if response.status_code in {429, 500, 502, 503, 504} and attempt < 3:
                time.sleep(30 if response.status_code == 429 else 2**attempt)
                continue
            if response.status_code != 200:
                raise RuntimeError(f"Embedding provider returned HTTP {response.status_code}")
            vectors = response.json().get("embeddings", [])
            if len(vectors) != len(texts):
                raise RuntimeError("Embedding response count mismatch")
            return [normalize(v["values"]) for v in vectors]
    finally:
        if owned:
            client.close()
