"""Encrypted, expiring OCR cache keyed by page pixels, provider and adapter version."""

import hashlib
import json
import sqlite3
import time
from pathlib import Path

from app.storage import decrypt, encrypt


class OCRCache:
    def __init__(self, folder, key, ttl=2592000):
        Path(folder).mkdir(parents=True, exist_ok=True)
        self.path = str(Path(folder) / "ocr-cache.sqlite3")
        self.key, self.ttl = key, ttl
        with sqlite3.connect(self.path) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS cache (id TEXT PRIMARY KEY, expires REAL, result BLOB)"
            )
            db.execute("DELETE FROM cache WHERE expires < ?", (time.time(),))

    @staticmethod
    def identity(image, engine):
        h = hashlib.sha256(
            f"preprocess-v1:{image.size}:{engine.name}:{engine.cache_version}".encode()
        )
        h.update(image.convert("RGB").tobytes())
        return h.hexdigest()

    def get(self, key):
        with sqlite3.connect(self.path) as db:
            row = db.execute(
                "SELECT result FROM cache WHERE id=? AND expires>?", (key, time.time())
            ).fetchone()
        if row:
            try:
                return json.loads(decrypt(row[0], self.key, "cache/" + key))
            except Exception:
                return None
        return None

    def put(self, key, result):
        value = encrypt(json.dumps(result).encode(), self.key, "cache/" + key)
        with sqlite3.connect(self.path) as db:
            db.execute(
                "INSERT OR REPLACE INTO cache VALUES (?,?,?)", (key, time.time() + self.ttl, value)
            )
