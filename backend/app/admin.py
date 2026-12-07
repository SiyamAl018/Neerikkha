"""Least-privilege admin API endpoints; operational metadata and audit only."""

from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Body, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from app.accounts import connect, require_admin
from app.daily_limits import DAILY_CASE_LIMIT, DAILY_DOCUMENT_LIMIT
from app.documents import DocumentType

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])

CASE_STATUSES = (
    "draft",
    "documents_ready",
    "queued",
    "processing",
    "needs_verification",
    "ready",
    "failed",
)
RoleType = Literal["buyer", "professional", "evaluator", "admin", "super_admin"]
CaseStatusType = Literal[
    "draft",
    "documents_ready",
    "queued",
    "processing",
    "needs_verification",
    "ready",
    "failed",
]


class ActionNote(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str | None = Field(default=None, max_length=250)


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _where_clause(clauses: list[str]) -> str:
    return (" WHERE " + " AND ".join(clauses)) if clauses else ""


def _paginated(connection, count_sql: str, rows_sql: str, params: list, limit: int, offset: int):
    total = connection.execute(count_sql, tuple(params)).fetchone()["total"]
    items = connection.execute(rows_sql, tuple([*params, limit, offset])).fetchall()
    return {"items": items, "total": total, "limit": limit, "offset": offset}


def _load_target_user(connection, user_id: UUID):
    user = connection.execute(
        "SELECT id,role,active FROM users WHERE id=%s FOR UPDATE", (user_id,)
    ).fetchone()
    if not user:
        raise HTTPException(404, "User not found")
    return user


@router.get("/stats")
def stats(request: Request):
    with connect(request) as connection:
        require_admin(request, connection)
        user_totals = connection.execute(
            "SELECT count(*) AS total, "
            "count(*) FILTER (WHERE active) AS active, "
            "count(*) FILTER (WHERE NOT active) AS inactive "
            "FROM users"
        ).fetchone()
        role_rows = connection.execute(
            "SELECT role, count(*) AS n FROM users GROUP BY role"
        ).fetchall()
        case_totals = connection.execute(
            "SELECT count(*) AS total, "
            "count(*) FILTER (WHERE deleted_at IS NULL) AS active, "
            "count(*) FILTER (WHERE deleted_at IS NOT NULL) AS deleted "
            "FROM cases"
        ).fetchone()
        status_rows = connection.execute(
            "SELECT status, count(*) AS n FROM cases WHERE deleted_at IS NULL GROUP BY status"
        ).fetchall()
        doc_totals = connection.execute(
            "SELECT count(*) AS active_count, coalesce(sum(d.byte_size), 0) AS total_bytes "
            "FROM documents d JOIN cases c ON c.id=d.case_id "
            "WHERE d.superseded_at IS NULL AND c.deleted_at IS NULL"
        ).fetchone()
        usage_today = connection.execute(
            "SELECT (now() AT TIME ZONE 'Asia/Dhaka')::date AS day, "
            "count(DISTINCT (user_id::text || ':' || case_id::text)) AS cases, "
            "count(*) FILTER (WHERE kind='document') AS documents, "
            "count(DISTINCT user_id) AS active_users "
            "FROM daily_usage_events "
            "WHERE usage_day = (now() AT TIME ZONE 'Asia/Dhaka')::date"
        ).fetchone()
        audit_24h = connection.execute(
            "SELECT count(*) AS n FROM audit_logs WHERE created_at >= now() - interval '24 hours'"
        ).fetchone()["n"]

        by_status = dict.fromkeys(CASE_STATUSES, 0)
        for row in status_rows:
            by_status[row["status"]] = row["n"]

        return {
            "users": {
                **user_totals,
                "by_role": {row["role"]: row["n"] for row in role_rows},
            },
            "cases": {
                **case_totals,
                "by_status": by_status,
            },
            "documents": doc_totals,
            "usage_today": {
                "day": str(usage_today["day"]),
                "cases": usage_today["cases"],
                "documents": usage_today["documents"],
                "active_users": usage_today["active_users"],
            },
            "audit_last_24h": audit_24h,
        }


@router.get("/users")
def list_users(
    request: Request,
    search: str | None = Query(default=None, max_length=100),
    role: RoleType | None = None,
    active: bool | None = None,
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    clauses: list[str] = []
    params: list = []
    if search and search.strip():
        pattern = f"%{_escape_like(search.strip().lower())}%"
        clauses.append(
            "(lower(u.email) LIKE %s ESCAPE '\\' OR lower(u.display_name) LIKE %s ESCAPE '\\')"
        )
        params.extend([pattern, pattern])
    if role is not None:
        clauses.append("u.role=%s")
        params.append(role)
    if active is not None:
        clauses.append("u.active=%s")
        params.append(active)
    where = _where_clause(clauses)

    count_sql = f"SELECT count(*) AS total FROM users u{where}"
    rows_sql = (
        "SELECT u.id, u.email, u.display_name, u.role, u.active, u.created_at, "
        "(SELECT count(*) FROM cases c WHERE c.owner_id=u.id AND c.deleted_at IS NULL) "
        "AS case_count, "
        "(SELECT count(DISTINCT e.case_id) FROM daily_usage_events e "
        "WHERE e.user_id=u.id AND e.usage_day=(now() AT TIME ZONE 'Asia/Dhaka')::date) "
        "AS today_cases_used, "
        "(SELECT count(*) FROM daily_usage_events e "
        "WHERE e.user_id=u.id AND e.kind='document' "
        "AND e.usage_day=(now() AT TIME ZONE 'Asia/Dhaka')::date) "
        "AS today_documents_used "
        f"FROM users u{where} "
        "ORDER BY u.created_at DESC, u.id DESC LIMIT %s OFFSET %s"
    )
    with connect(request) as connection:
        require_admin(request, connection)
        return _paginated(connection, count_sql, rows_sql, params, limit, offset)


@router.get("/users/{user_id}")
def user_details(user_id: UUID, request: Request):
    with connect(request) as connection:
        require_admin(request, connection)
        user = connection.execute(
            "SELECT id, email, display_name, role, active, created_at FROM users WHERE id=%s",
            (user_id,),
        ).fetchone()
        if not user:
            raise HTTPException(404, "User not found")
        active_sessions = connection.execute(
            "SELECT count(*) AS n FROM auth_sessions "
            "WHERE user_id=%s AND revoked_at IS NULL AND expires_at > now()",
            (user_id,),
        ).fetchone()["n"]
        last_login = connection.execute(
            "SELECT max(created_at) AS ts FROM audit_logs "
            "WHERE actor_id=%s AND action='login'",
            (user_id,),
        ).fetchone()["ts"]
        case_rows = connection.execute(
            "SELECT status, count(*) AS n FROM cases "
            "WHERE owner_id=%s AND deleted_at IS NULL GROUP BY status",
            (user_id,),
        ).fetchall()
        usage = connection.execute(
            "SELECT (now() AT TIME ZONE 'Asia/Dhaka')::date AS day, "
            "count(DISTINCT case_id) AS cases_used, "
            "count(*) FILTER (WHERE kind='document') AS documents_used "
            "FROM daily_usage_events "
            "WHERE user_id=%s AND usage_day=(now() AT TIME ZONE 'Asia/Dhaka')::date",
            (user_id,),
        ).fetchone()
        return {
            **user,
            "active_sessions": active_sessions,
            "last_login_at": last_login,
            "cases_by_status": {row["status"]: row["n"] for row in case_rows},
            "usage_today": {
                "day": str(usage["day"]),
                "cases_used": usage["cases_used"],
                "cases_limit": DAILY_CASE_LIMIT,
                "documents_used": usage["documents_used"],
                "documents_limit": DAILY_DOCUMENT_LIMIT,
            },
        }


@router.post("/users/{user_id}/deactivate")
def deactivate_user(
    user_id: UUID, request: Request, body: Annotated[ActionNote | None, Body()] = None
):
    del body
    with connect(request) as connection:
        admin = require_admin(request, connection)
        target = _load_target_user(connection, user_id)
        if target["id"] == admin["id"]:
            raise HTTPException(403, "Cannot modify your own account")
        if target["role"] in ("admin", "super_admin"):
            raise HTTPException(403, "Cannot modify admin accounts")
        if not target["active"]:
            raise HTTPException(409, "User is already inactive")
        connection.execute("UPDATE users SET active=false WHERE id=%s", (user_id,))
        revoked = connection.execute(
            "UPDATE auth_sessions SET revoked_at=now() "
            "WHERE user_id=%s AND revoked_at IS NULL",
            (user_id,),
        ).rowcount
        connection.execute(
            "INSERT INTO audit_logs(actor_id,action,target_id) "
            "VALUES (%s,'admin_user_deactivated',%s)",
            (admin["id"], user_id),
        )
        return {"id": target["id"], "active": False, "sessions_revoked": revoked}


@router.post("/users/{user_id}/activate")
def activate_user(
    user_id: UUID, request: Request, body: Annotated[ActionNote | None, Body()] = None
):
    del body
    with connect(request) as connection:
        admin = require_admin(request, connection)
        target = _load_target_user(connection, user_id)
        if target["role"] in ("admin", "super_admin"):
            raise HTTPException(403, "Cannot modify admin accounts")
        if target["active"]:
            raise HTTPException(409, "User is already active")
        connection.execute("UPDATE users SET active=true WHERE id=%s", (user_id,))
        connection.execute(
            "INSERT INTO audit_logs(actor_id,action,target_id) "
            "VALUES (%s,'admin_user_activated',%s)",
            (admin["id"], user_id),
        )
        return {"id": target["id"], "active": True}


@router.post("/users/{user_id}/revoke-sessions")
def revoke_user_sessions(
    user_id: UUID, request: Request, body: Annotated[ActionNote | None, Body()] = None
):
    del body
    with connect(request) as connection:
        admin = require_admin(request, connection)
        target = _load_target_user(connection, user_id)
        if target["id"] == admin["id"]:
            raise HTTPException(409, "Use /api/v1/auth/logout for your own session")
        revoked = connection.execute(
            "UPDATE auth_sessions SET revoked_at=now() "
            "WHERE user_id=%s AND revoked_at IS NULL AND expires_at > now()",
            (user_id,),
        ).rowcount
        connection.execute(
            "INSERT INTO audit_logs(actor_id,action,target_id) "
            "VALUES (%s,'admin_sessions_revoked',%s)",
            (admin["id"], user_id),
        )
        return {"id": target["id"], "sessions_revoked": revoked}


@router.get("/documents")
def list_documents(
    request: Request,
    case_status: CaseStatusType | None = None,
    document_type: DocumentType | None = None,
    user_id: UUID | None = None,
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    clauses = ["d.superseded_at IS NULL", "c.deleted_at IS NULL"]
    params: list = []
    if case_status is not None:
        clauses.append("c.status=%s")
        params.append(case_status)
    if document_type is not None:
        clauses.append("d.document_type=%s")
        params.append(document_type.value)
    if user_id is not None:
        clauses.append("c.owner_id=%s")
        params.append(user_id)
    where = _where_clause(clauses)

    joins = (
        "FROM documents d "
        "JOIN cases c ON c.id=d.case_id "
        "JOIN users u ON u.id=c.owner_id "
        "LEFT JOIN document_ocr o ON o.document_id=d.id"
    )
    count_sql = f"SELECT count(*) AS total {joins}{where}"
    rows_sql = (
        "SELECT d.id AS document_id, c.id AS case_id, c.reference AS case_reference, "
        "c.status AS case_status, c.ocr_started_at, c.ocr_progress, "
        "u.id AS owner_id, u.email AS owner_email, "
        "d.document_type, d.content_type, d.page_count, d.byte_size, d.type_confirmed, "
        "d.warnings, (o.document_id IS NOT NULL) AS has_ocr_result, "
        "o.reviewed_at, o.field_reviewed_at, d.created_at "
        f"{joins}{where} "
        "ORDER BY d.created_at DESC, d.id DESC LIMIT %s OFFSET %s"
    )
    with connect(request) as connection:
        require_admin(request, connection)
        return _paginated(connection, count_sql, rows_sql, params, limit, offset)


@router.get("/usage")
def list_usage(
    request: Request,
    day: date | None = None,
    user_id: UUID | None = None,
    at_limit: bool | None = None,
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    with connect(request) as connection:
        require_admin(request, connection)
        target_day = day or connection.execute(
            "SELECT (now() AT TIME ZONE 'Asia/Dhaka')::date AS day"
        ).fetchone()["day"]
        clauses = ["e.usage_day=%s"]
        params: list = [target_day]
        if user_id is not None:
            clauses.append("u.id=%s")
            params.append(user_id)
        where = _where_clause(clauses)

        having = ""
        if at_limit is True:
            having = (
                f" HAVING count(DISTINCT e.case_id) >= {DAILY_CASE_LIMIT} "
                f"OR count(*) FILTER (WHERE e.kind='document') >= {DAILY_DOCUMENT_LIMIT}"
            )
        elif at_limit is False:
            having = (
                f" HAVING count(DISTINCT e.case_id) < {DAILY_CASE_LIMIT} "
                f"AND count(*) FILTER (WHERE e.kind='document') < {DAILY_DOCUMENT_LIMIT}"
            )

        grouped = (
            "SELECT u.id AS user_id, u.email, u.display_name, u.active, "
            "count(DISTINCT e.case_id) AS cases_used, "
            f"{DAILY_CASE_LIMIT} AS cases_limit, "
            "count(*) FILTER (WHERE e.kind='document') AS documents_used, "
            f"{DAILY_DOCUMENT_LIMIT} AS documents_limit, "
            f"(count(DISTINCT e.case_id) >= {DAILY_CASE_LIMIT}) AS case_limit_reached, "
            f"(count(*) FILTER (WHERE e.kind='document') >= {DAILY_DOCUMENT_LIMIT}) "
            "AS document_limit_reached "
            "FROM daily_usage_events e JOIN users u ON u.id=e.user_id"
            f"{where} GROUP BY u.id, u.email, u.display_name, u.active{having}"
        )
        count_sql = f"SELECT count(*) AS total FROM ({grouped}) AS sub"
        rows_sql = (
            f"SELECT * FROM ({grouped}) AS sub "
            "ORDER BY cases_used DESC, documents_used DESC, email ASC LIMIT %s OFFSET %s"
        )
        result = _paginated(connection, count_sql, rows_sql, params, limit, offset)
        return {
            "day": str(target_day),
            "defaults": {
                "daily_case_limit": DAILY_CASE_LIMIT,
                "daily_document_limit": DAILY_DOCUMENT_LIMIT,
            },
            **result,
        }


@router.get("/audit-logs")
def list_audit_logs(
    request: Request,
    action: str | None = Query(default=None, max_length=100),
    actor_id: UUID | None = None,
    target_id: UUID | None = None,
    from_ts: datetime | None = None,
    to_ts: datetime | None = None,
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    clauses: list[str] = []
    params: list = []
    if action is not None and action.strip():
        clauses.append("a.action=%s")
        params.append(action.strip())
    if actor_id is not None:
        clauses.append("a.actor_id=%s")
        params.append(actor_id)
    if target_id is not None:
        clauses.append("a.target_id=%s")
        params.append(target_id)
    if from_ts is not None:
        clauses.append("a.created_at >= %s")
        params.append(from_ts)
    if to_ts is not None:
        clauses.append("a.created_at <= %s")
        params.append(to_ts)
    where = _where_clause(clauses)

    joins = "FROM audit_logs a LEFT JOIN users u ON u.id=a.actor_id"
    count_sql = f"SELECT count(*) AS total {joins}{where}"
    rows_sql = (
        "SELECT a.id, a.actor_id, u.email AS actor_email, u.role AS actor_role, "
        "a.action, a.target_id, a.created_at "
        f"{joins}{where} "
        "ORDER BY a.created_at DESC, a.id DESC LIMIT %s OFFSET %s"
    )
    with connect(request) as connection:
        require_admin(request, connection)
        return _paginated(connection, count_sql, rows_sql, params, limit, offset)
