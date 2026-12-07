"""Transactional daily allowances; deletion cannot refund completed activity."""

from fastapi import HTTPException

DAILY_CASE_LIMIT = 3
DAILY_DOCUMENT_LIMIT = 9


def consume(connection, user_id, case_id, kind):
    # Same lock across all case creation/uploads for this account, across workers.
    connection.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (str(user_id),))
    day = connection.execute("SELECT (now() AT TIME ZONE 'Asia/Dhaka')::date AS day").fetchone()[
        "day"
    ]
    usage = connection.execute(
        "SELECT count(DISTINCT case_id) AS cases, "
        "count(*) FILTER (WHERE kind='document') AS documents, "
        "coalesce(bool_or(case_id=%s),false) AS known_case "
        "FROM daily_usage_events WHERE user_id=%s AND usage_day=%s",
        (case_id, user_id, day),
    ).fetchone()
    if not usage["known_case"] and usage["cases"] >= DAILY_CASE_LIMIT:
        raise HTTPException(429, "daily_case_limit")
    if kind == "document" and usage["documents"] >= DAILY_DOCUMENT_LIMIT:
        raise HTTPException(429, "daily_document_limit")
    connection.execute(
        "INSERT INTO daily_usage_events(user_id,usage_day,case_id,kind) VALUES (%s,%s,%s,%s)",
        (user_id, day, case_id, kind),
    )
