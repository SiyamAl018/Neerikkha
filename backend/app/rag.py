"""Authenticated RAG routes; case facts are always loaded server-side."""

from contextlib import contextmanager
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from redis import Redis
from redis.exceptions import RedisError
from starlette.concurrency import run_in_threadpool

from app.accounts import connect, identity
from app.daily_limits import consume
from app.file_validation import MAX_BYTES, InvalidFile, validate_file
from app.land_parser import FIELDS
from app.rag_service import RAGError, answer_question, read_secret

router = APIRouter(prefix="/api/v1/rag", tags=["RAG"])


def authorize(request):
    with connect(request) as connection:
        user = identity(request, connection)
        if user["role"] not in {"buyer", "professional"}:
            raise HTTPException(403, "Not permitted")
        return user["id"]


@contextmanager
def user_job(request, user_id):
    client = Redis.from_url(
        request.app.state.settings.redis_url.get_secret_value(),
        socket_timeout=3,
        socket_connect_timeout=3,
    )
    name, token = f"rag:active:{user_id}", str(uuid4())
    acquired = False
    try:
        acquired = client.set(name, token, nx=True, ex=900)
        if not acquired:
            raise HTTPException(429, "rag_busy")
        yield
    except RedisError:
        raise HTTPException(503, "rag_unavailable") from None
    finally:
        if acquired:
            try:
                client.eval(
                    "if redis.call('get',KEYS[1])==ARGV[1] then "
                    "return redis.call('del',KEYS[1]) end return 0",
                    1,
                    name,
                    token,
                )
            except RedisError:
                pass
        client.close()


class Turn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=2, max_length=2000)
    history: list[Turn] = Field(default_factory=list, max_length=6)

    @field_validator("question")
    @classmethod
    def nonempty(cls, value):
        if len(value.strip()) < 2:
            raise ValueError("Empty question")
        return value.strip()


@router.post("/ask")
def ask(body: Question, request: Request):
    user = authorize(request)
    with user_job(request, user):
        return answer_question(
            body.question,
            request.app.state.settings,
            history=[turn.model_dump() for turn in body.history],
        )


class CaseQuestion(BaseModel):
    fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")


@router.post("/cases/{case_id}/solution")
def solution(case_id: UUID, body: CaseQuestion, request: Request):
    from app.ocr import results

    user = authorize(request)
    state = results(case_id, request)  # Enforces case ownership, including tombstones.
    handoff = state["comparison"]["rag_handoff"]
    if state["status"] in {"queued", "processing"} or not handoff["required"]:
        raise HTTPException(409, "rag_no_mismatch")
    if handoff["fingerprint"] != body.fingerprint:
        raise HTTPException(409, "rag_case_changed")
    queries = [
        f"দলিল খতিয়ান নামজারিতে {FIELDS.get(issue['field'], issue['field'])} "
        "অমিল হলে যাচাই ও সংশোধনের করণীয় কী?"
        for issue in handoff["issues"]
    ]
    with user_job(request, user):
        answer = answer_question(
            "এই কেসের অমিল ব্যাখ্যা করুন এবং সূত্র অনুযায়ী যাচাই ও সংশোধনের করণীয় জানান।",
            request.app.state.settings,
            context=handoff["payload"],
            queries=queries,
        )
        current = results(case_id, request)
        if (
            current["status"] in {"queued", "processing"}
            or current["comparison"]["rag_handoff"].get("fingerprint") != body.fingerprint
        ):
            raise HTTPException(409, "rag_case_changed")
        return {**answer, "fingerprint": body.fingerprint}


def read_deed(data, request, user):
    from app.gemini_fields import run
    from app.ocr_types import OCRError

    try:
        validate_file(data)
    except InvalidFile as error:
        raise HTTPException(422, str(error)) from None
    settings = request.app.state.settings
    read_secret(settings.rag_supabase_key_file)
    key = read_secret(settings.rag_key_file)
    # Standalone reads count towards the same daily 3-case/9-document allowance.
    reading_id = uuid4()
    with user_job(request, user):
        with connect(request) as connection:
            consume(connection, user, reading_id, "document")
        try:
            reading_settings = settings.model_copy(
                update={
                    "gemini_api_key": SecretStr(key),
                    "gemini_key_file": settings.rag_key_file,
                    "gemini_model": settings.rag_model,
                    "ocr_cache_dir": "",
                }
            )
            extracted = run(data, "deed", reading_settings)
            classification = extracted["classification"]
            if not classification["needs_review"] and classification["document_type"] != "deed":
                raise OCRError("not_a_deed")
        except Exception as error:
            with connect(request) as connection:
                connection.execute(
                    "DELETE FROM daily_usage_events WHERE user_id=%s AND case_id=%s",
                    (user, reading_id),
                )
            if isinstance(error, OCRError):
                raise RAGError("rag_reading_failed") from None
            raise
        facts = extracted["field_data"]["fields"]
        try:
            answer = answer_question(
                "এই দলিল থেকে পাওয়া তথ্য সহজ বাংলায় ব্যাখ্যা করুন। কী কী তথ্য পড়া যায়নি "
                "এবং আর কী যাচাই করতে হবে জানান। মালিকানা বা বৈধতার চূড়ান্ত সিদ্ধান্ত দেবেন না।",
                settings,
                context={"fields": facts, "classification": extracted["classification"]},
                queries=["দলিলের ক্রেতা পিতা মৌজা জেএল দাগ জমির পরিমাণ শ্রেণি পড়া ও যাচাই"],
            )
        except RAGError as error:
            # Successful extraction remains useful even if the explanation provider is down.
            answer = {
                "status": "unavailable",
                "paragraphs": [],
                "sources": [],
                "clarification_questions": [],
                "error": str(error),
            }
        return {"fields": facts, "classification": extracted["classification"], "answer": answer}


@router.post("/deed")
async def deed(request: Request):
    user = await run_in_threadpool(authorize, request)
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_BYTES:
            raise HTTPException(413, "file_size")
        data.extend(chunk)
    return await run_in_threadpool(read_deed, bytes(data), request, user)
