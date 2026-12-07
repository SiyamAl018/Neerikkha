"""One-time, idempotent bootstrap for the dedicated admin account."""

import argparse
from pathlib import Path

import psycopg
from email_validator import EmailNotValidError, validate_email
from psycopg.rows import dict_row
from pydantic_core import PydanticCustomError

from app.accounts import Registration, password_hash
from app.config import Settings

DEFAULT_ADMIN_EMAIL = "oddbenchers@gmail.com"
DEFAULT_DISPLAY_NAME = "Neerikkha Admin"


def read_admin_password(
    settings: Settings, password_file: str | None = None, *, enforce_policy: bool = True
) -> str:
    """Read the bootstrap password from a secret file or environment without logging it."""
    path = (password_file or settings.admin_password_file).strip()
    if path:
        try:
            password = Path(path).read_text(encoding="utf-8-sig").rstrip("\r\n")
        except OSError:
            raise ValueError("Admin password file could not be read") from None
    else:
        password = settings.admin_password.get_secret_value()
    if not password or len(password) > 128:
        raise ValueError(
            "Set NEERIKKHA_ADMIN_PASSWORD_FILE or NEERIKKHA_ADMIN_PASSWORD before bootstrapping"
        )
    if not enforce_policy:
        return password
    try:
        return Registration.strong_password(password)
    except PydanticCustomError as exc:
        raise ValueError("Admin password does not meet strength requirements") from exc


def normalize_admin_email(email: str) -> str:
    try:
        return validate_email(
            email.strip(), check_deliverability=False, allow_smtputf8=False
        ).normalized.lower()
    except EmailNotValidError:
        raise ValueError("Invalid admin email format") from None


def provision_admin(
    connection,
    *,
    email: str = DEFAULT_ADMIN_EMAIL,
    password: str,
    display_name: str = DEFAULT_DISPLAY_NAME,
    rotate_password: bool = False,
) -> dict:
    """Create or verify the dedicated admin account inside a transaction."""
    normalized = normalize_admin_email(email)
    existing = connection.execute(
        "SELECT id,role,active FROM users WHERE lower(email)=%s FOR UPDATE",
        (normalized,),
    ).fetchone()
    if existing is None:
        digest = password_hash(password)
        row = connection.execute(
            "INSERT INTO users(email,display_name,password_hash,role,active) "
            "VALUES (%s,%s,%s,'admin',true) RETURNING id,email,role,active",
            (normalized, display_name, digest),
        ).fetchone()
        connection.execute(
            "INSERT INTO audit_logs(actor_id,action,target_id) "
            "VALUES (%s,'admin_bootstrapped',%s)",
            (row["id"], row["id"]),
        )
        return {"status": "created", "id": row["id"], "email": row["email"], "role": row["role"]}

    role = existing["role"] if isinstance(existing, dict) else existing[1]
    user_id = existing["id"] if isinstance(existing, dict) else existing[0]
    active = existing["active"] if isinstance(existing, dict) else existing[2]
    if role != "admin":
        raise RuntimeError("Existing non-admin user holds this email")

    if rotate_password:
        digest = password_hash(password)
        connection.execute(
            "UPDATE users SET password_hash=%s,active=true WHERE id=%s",
            (digest, user_id),
        )
        connection.execute(
            "UPDATE auth_sessions SET revoked_at=now() WHERE user_id=%s AND revoked_at IS NULL",
            (user_id,),
        )
        connection.execute(
            "INSERT INTO audit_logs(actor_id,action,target_id) "
            "VALUES (%s,'admin_password_rotated',%s)",
            (user_id, user_id),
        )
        return {"status": "rotated", "id": user_id, "email": normalized, "role": "admin"}

    if not active:
        connection.execute("UPDATE users SET active=true WHERE id=%s", (user_id,))
    return {"status": "exists", "id": user_id, "email": normalized, "role": "admin"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Provision the dedicated Neerikkha admin account.")
    parser.add_argument("--password-file", default=None, help="Path to file with admin password")
    parser.add_argument(
        "--rotate-password",
        action="store_true",
        help="Update password hash and revoke active sessions if admin already exists",
    )
    parser.add_argument(
        "--allow-dev-password",
        action="store_true",
        help="Allow a local development password that bypasses signup complexity rules",
    )
    parser.add_argument(
        "--if-configured",
        action="store_true",
        help="Exit cleanly with code 0 when no admin password source is present",
    )
    args = parser.parse_args(argv)

    settings = Settings()
    if args.if_configured:
        path = (args.password_file or settings.admin_password_file).strip()
        has_file = bool(path and Path(path).is_file())
        has_env = bool(settings.admin_password.get_secret_value())
        if not has_file and not has_env:
            print("Admin bootstrap skipped: no password configured")
            return 0
    password = read_admin_password(
        settings, args.password_file, enforce_policy=not args.allow_dev_password
    )
    dsn = settings.database_url.get_secret_value()
    with psycopg.connect(dsn, row_factory=dict_row) as connection:
        result = provision_admin(
            connection,
            email=settings.admin_email or DEFAULT_ADMIN_EMAIL,
            password=password,
            rotate_password=args.rotate_password,
        )
    print(f"Admin bootstrap {result['status']}: {result['email']} ({result['role']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
