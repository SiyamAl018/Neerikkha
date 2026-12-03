"""Delete only synthetic cases created here; never enqueue OCR or touch real cases."""

from uuid import uuid4

import httpx
import psycopg

from app.config import Settings

users = []
settings = Settings()
try:
    with httpx.Client(base_url="http://web", timeout=30) as client:
        tokens = []
        for _ in range(2):
            payload = {
                "email": f"delete-{uuid4()}@example.com",
                "password": "Synthetic-Delete-42!",
                "display_name": "Synthetic deletion test",
            }
            r = client.post("/api/v1/auth/register", json=payload)
            assert r.status_code == 201
            users.append(r.json()["id"])
            r = client.post("/api/v1/auth/login", json=payload)
            assert r.status_code == 200
            tokens.append({"Authorization": "Bearer " + r.json()["access_token"]})
        for status in (
            "draft",
            "documents_ready",
            "queued",
            "processing",
            "needs_verification",
            "failed",
        ):
            r = client.post(
                "/api/v1/cases",
                headers=tokens[0],
                json={"reference": "Synthetic deletion", "mouza": "Example", "survey_type": "BS"},
            )
            assert r.status_code == 201
            case_id = r.json()["id"]
            with psycopg.connect(settings.database_url.get_secret_value()) as db:
                db.execute(
                    "UPDATE cases SET status=%s WHERE id=%s AND owner_id=%s",
                    (status, case_id, users[0]),
                )
            path = "/api/v1/cases/" + case_id
            assert client.delete(path).status_code == 401
            assert client.delete(path, headers=tokens[1]).status_code == 404
            assert client.delete(path, headers=tokens[0]).status_code == 204
            assert client.get(path + "/readiness", headers=tokens[0]).status_code == 404
            assert all(
                c["id"] != case_id for c in client.get("/api/v1/cases", headers=tokens[0]).json()
            )
        print("PASS: owner-only deletion in all six case statuses; deleted cases are inaccessible.")
finally:
    with psycopg.connect(settings.database_url.get_secret_value()) as db:
        for user_id in users:
            db.execute("DELETE FROM cases WHERE owner_id=%s", (user_id,))
            db.execute("DELETE FROM audit_logs WHERE actor_id=%s", (user_id,))
            db.execute("DELETE FROM users WHERE id=%s", (user_id,))
