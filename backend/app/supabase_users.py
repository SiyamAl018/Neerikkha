"""Supabase REST client for syncing and tracking user accounts and activity."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

import httpx

logger = logging.getLogger("neerikkha")

_LOCAL_KEY_CANDIDATES = (
    Path(__file__).resolve().parents[2] / ".secrets" / "supabase-rag-key.txt",
    Path(".secrets/supabase-rag-key.txt"),
)


def _resolve_url(settings) -> str | None:
    raw = (
        getattr(settings, "supabase_url", "") or getattr(settings, "rag_supabase_url", "")
    ).strip().rstrip("/")
    if not raw:
        return None
    parsed = urlparse(raw)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or not parsed.hostname.endswith(".supabase.co")
    ):
        return None
    return raw


def _resolve_key(settings) -> str | None:
    candidates = [
        getattr(settings, "supabase_key_file", ""),
        getattr(settings, "rag_supabase_key_file", ""),
        *(str(p) for p in _LOCAL_KEY_CANDIDATES),
    ]
    for path_str in candidates:
        if not path_str:
            continue
        try:
            value = Path(path_str).read_text().strip()
            if value:
                return value
        except OSError:
            continue
    return None


def _headers(key: str, *, prefer: str | None = None) -> dict[str, str]:
    headers = {"apikey": key, "Content-Type": "application/json"}
    if not key.startswith("sb_secret_"):
        headers["Authorization"] = f"Bearer {key}"
    if prefer:
        headers["Prefer"] = prefer
    return headers


def configured(settings) -> bool:
    return bool(_resolve_url(settings) and _resolve_key(settings))


def sync_user(
    user: dict,
    settings,
    *,
    last_login: bool = False,
    cases_count: int | None = None,
) -> bool:
    """Upsert a user record into Supabase `user_accounts`. Fails safe on network/schema errors."""
    url, key = _resolve_url(settings), _resolve_key(settings)
    if not url or not key:
        return False

    now = datetime.now(UTC).isoformat()
    payload: dict = {
        "id": str(user["id"]),
        "email": str(user["email"]).lower(),
        "display_name": user["display_name"],
        "role": user.get("role", "buyer"),
        "active": bool(user.get("active", True)),
        "updated_at": now,
    }
    if user.get("created_at") is not None:
        created = user["created_at"]
        payload["created_at"] = (
            created.isoformat() if hasattr(created, "isoformat") else str(created)
        )
    if last_login:
        payload["last_login_at"] = now
    if cases_count is not None:
        payload["cases_count"] = int(cases_count)

    try:
        with httpx.Client(timeout=httpx.Timeout(5.0, connect=3.0), trust_env=False) as client:
            response = client.post(
                f"{url}/rest/v1/user_accounts?on_conflict=id",
                headers=_headers(key, prefer="resolution=merge-duplicates,return=minimal"),
                json=payload,
            )
        if response.status_code not in (200, 201, 204):
            logger.warning("supabase_user_sync_failed", extra={"status_code": response.status_code})
            return False
        return True
    except httpx.HTTPError:
        logger.warning("supabase_user_sync_unavailable")
        return False


def log_activity(
    user_id: str | None,
    action: str,
    settings,
    *,
    email: str | None = None,
    target_id: str | None = None,
    metadata: dict | None = None,
) -> bool:
    """Insert an activity event into Supabase `user_activity_logs`."""
    url, key = _resolve_url(settings), _resolve_key(settings)
    if not url or not key:
        return False

    payload: dict = {
        "action": action,
        "metadata": metadata or {},
    }
    if user_id is not None:
        payload["user_id"] = str(user_id)
    if email is not None:
        payload["email"] = email.lower()
    if target_id is not None:
        payload["target_id"] = str(target_id)

    try:
        with httpx.Client(timeout=httpx.Timeout(5.0, connect=3.0), trust_env=False) as client:
            response = client.post(
                f"{url}/rest/v1/user_activity_logs",
                headers=_headers(key, prefer="return=minimal"),
                json=payload,
            )
        if response.status_code not in (200, 201, 204):
            logger.warning(
                "supabase_activity_log_failed",
                extra={"status_code": response.status_code},
            )
            return False
        return True
    except httpx.HTTPError:
        logger.warning("supabase_activity_log_unavailable")
        return False


_USER_SELECT = (
    "id,email,display_name,role,active,cases_count,last_login_at,created_at,updated_at"
)


def list_users(settings, limit: int = 100) -> list[dict] | None:
    """Fetch tracked users from Supabase `user_accounts`. Returns None if unavailable."""
    url, key = _resolve_url(settings), _resolve_key(settings)
    if not url or not key:
        return None
    try:
        with httpx.Client(timeout=httpx.Timeout(5.0, connect=3.0), trust_env=False) as client:
            response = client.get(
                f"{url}/rest/v1/user_accounts",
                headers=_headers(key),
                params={
                    "select": _USER_SELECT,
                    "order": "created_at.desc",
                    "limit": str(max(1, min(limit, 500))),
                },
            )
        if response.status_code != 200:
            return None
        data = response.json()
        return data if isinstance(data, list) else None
    except (httpx.HTTPError, ValueError):
        return None


def get_user_details(user_id: str, settings, activity_limit: int = 25) -> dict | None:
    """Fetch a single tracked user and recent activity from Supabase."""
    url, key = _resolve_url(settings), _resolve_key(settings)
    if not url or not key:
        return None
    try:
        with httpx.Client(timeout=httpx.Timeout(5.0, connect=3.0), trust_env=False) as client:
            user_resp = client.get(
                f"{url}/rest/v1/user_accounts",
                headers=_headers(key),
                params={
                    "select": _USER_SELECT,
                    "id": f"eq.{user_id}",
                    "limit": "1",
                },
            )
            if user_resp.status_code != 200:
                return None
            rows = user_resp.json()
            if not isinstance(rows, list) or not rows:
                return None
            profile = rows[0]

            act_resp = client.get(
                f"{url}/rest/v1/user_activity_logs",
                headers=_headers(key),
                params={
                    "select": "id,action,target_id,metadata,created_at",
                    "user_id": f"eq.{user_id}",
                    "order": "created_at.desc",
                    "limit": str(max(1, min(activity_limit, 100))),
                },
            )
            activity = act_resp.json() if act_resp.status_code == 200 else []
            return {
                "user": profile,
                "activity": activity if isinstance(activity, list) else [],
                "source": "supabase",
            }
    except (httpx.HTTPError, ValueError):
        return None