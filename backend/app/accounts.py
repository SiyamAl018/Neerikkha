import hashlib
import hmac
import secrets
import string
from typing import Literal
from uuid import UUID

from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from pydantic_core import PydanticCustomError

from app import supabase_users

router = APIRouter(prefix="/api/v1")


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email", mode="before")
    @classmethod
    def trim_email(cls, value):
        return value.strip() if isinstance(value, str) else value


class Registration(Credentials):
    display_name: str = Field(min_length=1, max_length=100)

    @field_validator("email")
    @classmethod
    def valid_email(cls, value):
        try:
            return validate_email(
                value, check_deliverability=False, allow_smtputf8=False
            ).normalized.lower()
        except EmailNotValidError:
            raise PydanticCustomError("email_format", "Invalid email format") from None

    @field_validator("password")
    @classmethod
    def strong_password(cls, value):
        if not (
            len(value) >= 8
            and any(c in string.ascii_uppercase for c in value)
            and any(c in string.ascii_lowercase for c in value)
            and any(c in string.digits for c in value)
            and any(c in string.punctuation for c in value)
        ):
            raise PydanticCustomError("password_policy", "Password does not meet requirements")
        return value


class NewCase(BaseModel):
    reference: str = Field(min_length=1, max_length=100)
    mouza: str = Field(min_length=1, max_length=100)
    survey_type: Literal["CS", "SA", "RS", "BS"]


def password_hash(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1)
    return f"scrypt${salt}${digest.hex()}"


def connect(request):
    import psycopg
    from psycopg.rows import dict_row

    return psycopg.connect(
        request.app.state.settings.database_url.get_secret_value(),
        row_factory=dict_row,
        connect_timeout=3,
    )


def identity(request, connection):
    header = request.headers.get("authorization", "")
    if not header.startswith("Bearer ") or len(header) > 256:
        raise HTTPException(401, "Authentication required")
    digest = hashlib.sha256(header[7:].encode()).hexdigest()
    user = connection.execute(
        "SELECT u.id,u.email,u.display_name,u.role,s.id AS session_id FROM users u "
        "JOIN auth_sessions s ON s.user_id=u.id WHERE s.token_hash=%s "
        "AND s.revoked_at IS NULL AND s.expires_at>now() AND u.active",
        (digest,),
    ).fetchone()
    if not user:
        raise HTTPException(401, "Authentication required")
    return user


def throttle(request):
    from redis import Redis

    key = hashlib.sha256(
        (request.client.host if request.client else "unknown").encode()
    ).hexdigest()
    with Redis.from_url(
        request.app.state.settings.redis_url.get_secret_value(), socket_timeout=3
    ) as cache:
        count = cache.eval(
            "local n=redis.call('INCR',KEYS[1]); "
            "if n==1 then redis.call('EXPIRE',KEYS[1],60) end; return n",
            1,
            "auth-attempt:" + key,
        )
    if count > 10:
        raise HTTPException(429, "Try again later")


@router.post("/auth/register", status_code=201)
def register(body: Registration, request: Request):
    from psycopg.errors import UniqueViolation

    throttle(request)
    try:
        with connect(request) as connection:
            user = connection.execute(
                "INSERT INTO users(email,display_name,password_hash,role) "
                "VALUES (%s,%s,%s,'buyer') RETURNING id,email,display_name,role,active,created_at",
                (body.email.lower(), body.display_name, password_hash(body.password)),
            ).fetchone()
    except UniqueViolation:
        raise HTTPException(409, "Registration unavailable") from None
    settings = request.app.state.settings
    supabase_users.sync_user(user, settings, cases_count=0)
    supabase_users.log_activity(str(user["id"]), "register", settings, email=user["email"])
    return {
        "id": user["id"],
        "email": user["email"],
        "display_name": user["display_name"],
        "role": user["role"],
    }


@router.post("/auth/login")
def login(body: Credentials, request: Request):
    throttle(request)
    with connect(request) as connection:
        user = connection.execute(
            "SELECT * FROM users WHERE lower(email)=%s", (body.email.lower(),)
        ).fetchone()
        stored = user["password_hash"] if user else password_hash("dummy-password-value")
        parts = stored.split("$")
        valid = len(parts) == 3 and parts[0] == "scrypt"
        if valid:
            valid = hmac.compare_digest(password_hash(body.password, parts[1]), stored)
        if not valid or not user or not user["active"] or user["role"] in ("admin", "super_admin"):
            raise HTTPException(401, "Invalid credentials")
        token = secrets.token_urlsafe(48)
        connection.execute(
            "INSERT INTO auth_sessions(user_id,token_hash,expires_at) "
            "VALUES (%s,%s,now()+interval '30 minutes')",
            (user["id"], hashlib.sha256(token.encode()).hexdigest()),
        )
        connection.execute(
            "INSERT INTO audit_logs(actor_id,action) VALUES (%s,'login')", (user["id"],)
        )
        case_row = connection.execute(
            "SELECT count(*) AS total FROM cases WHERE owner_id=%s AND deleted_at IS NULL",
            (user["id"],),
        ).fetchone()
    settings = request.app.state.settings
    supabase_users.sync_user(
        user,
        settings,
        last_login=True,
        cases_count=case_row["total"] if case_row else 0,
    )
    supabase_users.log_activity(str(user["id"]), "login", settings, email=user["email"])
    return {"access_token": token, "token_type": "bearer", "expires_in": 1800}


@router.get("/auth/me")
def me(request: Request):
    with connect(request) as connection:
        user = identity(request, connection)
        user.pop("session_id")
        details = connection.execute(
            "SELECT created_at, (SELECT count(*) FROM cases c WHERE c.owner_id=u.id "
            "AND c.deleted_at IS NULL) AS cases_count FROM users u WHERE u.id=%s",
            (user["id"],),
        ).fetchone()
        if details:
            user["created_at"] = details["created_at"]
            user["cases_count"] = details["cases_count"]
        return user


@router.post("/auth/logout", status_code=204)
def logout(request: Request):
    with connect(request) as connection:
        user = identity(request, connection)
        connection.execute(
            "UPDATE auth_sessions SET revoked_at=now() WHERE id=%s", (user["session_id"],)
        )
    supabase_users.log_activity(
        str(user["id"]), "logout", request.app.state.settings, email=user["email"]
    )


@router.get("/users")
def list_tracked_users(request: Request):
    with connect(request) as connection:
        identity(request, connection)
        remote = supabase_users.list_users(request.app.state.settings)
        if remote is not None:
            return {"source": "supabase", "users": remote}
        rows = connection.execute(
            "SELECT u.id, u.email, u.display_name, u.role, u.active, u.created_at, "
            "(SELECT count(*) FROM cases c WHERE c.owner_id=u.id AND c.deleted_at IS NULL) "
            "AS cases_count, "
            "(SELECT max(a.created_at) FROM audit_logs a "
            "WHERE a.actor_id=u.id AND a.action='login') AS last_login_at "
            "FROM users u ORDER BY u.created_at DESC LIMIT 100"
        ).fetchall()
        return {"source": "local", "users": rows}


@router.get("/users/{user_id}")
def tracked_user_details(user_id: UUID, request: Request):
    with connect(request) as connection:
        identity(request, connection)
        remote = supabase_users.get_user_details(str(user_id), request.app.state.settings)
        if remote is not None:
            return remote
        user = connection.execute(
            "SELECT u.id, u.email, u.display_name, u.role, u.active, u.created_at, "
            "(SELECT count(*) FROM cases c WHERE c.owner_id=u.id AND c.deleted_at IS NULL) "
            "AS cases_count, "
            "(SELECT max(a.created_at) FROM audit_logs a "
            "WHERE a.actor_id=u.id AND a.action='login') AS last_login_at "
            "FROM users u WHERE u.id=%s",
            (user_id,),
        ).fetchone()
        if not user:
            raise HTTPException(404, "User not found")
        activity = connection.execute(
            "SELECT id, action, target_id, created_at FROM audit_logs "
            "WHERE actor_id=%s ORDER BY created_at DESC LIMIT 25",
            (user_id,),
        ).fetchall()
        return {"source": "local", "user": user, "activity": activity}


@router.post("/cases", status_code=201)
def create_case(body: NewCase, request: Request):
    from uuid import uuid4

    from app.daily_limits import consume

    with connect(request) as connection:
        user = identity(request, connection)
        if user["role"] not in ("buyer", "professional"):
            raise HTTPException(403, "Not permitted")
        case_id = uuid4()
        consume(connection, user["id"], case_id, "case")
        case = connection.execute(
            "INSERT INTO cases(id,owner_id,reference,mouza,survey_type) VALUES (%s,%s,%s,%s,%s) "
            "RETURNING id,reference,mouza,survey_type,status",
            (case_id, user["id"], body.reference, body.mouza, body.survey_type),
        ).fetchone()
        case_row = connection.execute(
            "SELECT count(*) AS total FROM cases WHERE owner_id=%s AND deleted_at IS NULL",
            (user["id"],),
        ).fetchone()
    settings = request.app.state.settings
    supabase_users.sync_user(
        user,
        settings,
        cases_count=case_row["total"] if case_row else None,
    )
    supabase_users.log_activity(
        str(user["id"]),
        "case_created",
        settings,
        email=user["email"],
        target_id=str(case_id),
        metadata={"reference": body.reference, "mouza": body.mouza},
    )
    return case


@router.get("/cases/{case_id}")
def read_case(case_id: UUID, request: Request):
    with connect(request) as connection:
        user = identity(request, connection)
        case = connection.execute(
            "SELECT id,reference,mouza,survey_type,status FROM cases "
            "WHERE id=%s AND owner_id=%s AND deleted_at IS NULL",
            (case_id, user["id"]),
        ).fetchone()
        if not case:
            raise HTTPException(404, "Case not found")
        return case


@router.get("/cases")
def list_cases(request: Request):
    with connect(request) as connection:
        user = identity(request, connection)
        return connection.execute(
            "SELECT id,reference,mouza,survey_type,status FROM cases "
            "WHERE owner_id=%s AND deleted_at IS NULL ORDER BY created_at DESC LIMIT 100",
            (user["id"],),
        ).fetchall()


@router.post("/auth/renew")
def renew(request: Request):
    with connect(request) as connection:
        user = identity(request, connection)
        token = secrets.token_urlsafe(48)
        result = connection.execute(
            "UPDATE auth_sessions SET token_hash=%s,expires_at=now()+interval '30 minutes' "
            "WHERE id=%s AND revoked_at IS NULL AND expires_at>now() AND token_hash=%s",
            (
                hashlib.sha256(token.encode()).hexdigest(),
                user["session_id"],
                hashlib.sha256(request.headers["authorization"][7:].encode()).hexdigest(),
            ),
        )
        if result.rowcount != 1:
            raise HTTPException(401, "Authentication required")
        return {"access_token": token, "token_type": "bearer", "expires_in": 1800}