"""Verify real PostgreSQL quota transactions with synthetic data, rolled back."""

from uuid import uuid4

import psycopg
from fastapi import HTTPException
from psycopg.rows import dict_row

from app.config import Settings
from app.daily_limits import consume

with psycopg.connect(Settings().database_url.get_secret_value(), row_factory=dict_row) as db:
    try:
        uid = uuid4()
        db.execute(
            "INSERT INTO users(id,email,display_name,password_hash) "
            "VALUES (%s,%s,'Quota test','disabled')",
            (uid, f"quota-{uid}@example.invalid"),
        )
        ids = [uuid4() for _ in range(4)]
        for cid in ids[:3]:
            consume(db, uid, cid, "case")
        for index in range(9):
            consume(db, uid, ids[index % 3], "document")
        for cid, kind, code in [
            (ids[3], "case", "daily_case_limit"),
            (ids[0], "document", "daily_document_limit"),
        ]:
            try:
                with db.transaction():
                    consume(db, uid, cid, kind)
            except HTTPException as exc:
                assert exc.detail == code
            else:
                raise AssertionError("Limit bypassed")
        # Failed operations consume nothing; yesterday's activity cannot block today.
        assert (
            db.execute(
                "SELECT count(*) AS n FROM daily_usage_events WHERE user_id=%s", (uid,)
            ).fetchone()["n"]
            == 12
        )
        db.execute("UPDATE daily_usage_events SET usage_day=usage_day-1 WHERE user_id=%s", (uid,))
        consume(db, uid, ids[3], "case")
        consume(db, uid, ids[3], "document")
        print("PASS: 3 cases/9 documents, rejected overflow, rollback and daily reset")
    finally:
        db.rollback()
