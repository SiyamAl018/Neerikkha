from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app import rag, rag_service
from app.config import Settings


def sources():
    return [
        {"id": "source1", "content": "প্রয়োজনীয় কাগজপত্র যাচাই করুন।", "metadata": {}, "similarity": 0.8}
    ]


def answer(source="source1", quote="কাগজপত্র যাচাই করুন"):
    return rag_service.GeneratedAnswer(
        status="answered",
        paragraphs=[
            {"text": "কাগজপত্র যাচাই করতে হবে।", "citations": [{"source_id": source, "quote": quote}]}
        ],
        clarification_questions=[],
    )


def test_valid_citation():
    result = rag_service.validate_answer(answer(), sources())
    assert result["sources"][0]["id"] == "source1"


@pytest.mark.parametrize("value", [answer("invented"), answer(quote="মিথ্যা উদ্ধৃতি")])
def test_fabricated_citations_rejected(value):
    with pytest.raises(rag_service.RAGError, match="rag_invalid_citation"):
        rag_service.validate_answer(value, sources())


def test_empty_retrieval_skips_generation(monkeypatch):
    monkeypatch.setattr(rag_service, "read_secret", lambda _: "synthetic")
    monkeypatch.setattr(rag_service, "embed", lambda *a, **k: [[1]])
    monkeypatch.setattr(rag_service, "search", lambda *a, **k: [])
    generation = Mock()
    monkeypatch.setattr(rag_service, "generate", generation)
    assert rag_service.answer_question("question", Settings())["status"] == "insufficient_evidence"
    generation.assert_not_called()


def test_followup_uses_prior_questions(monkeypatch):
    monkeypatch.setattr(rag_service, "read_secret", lambda _: "synthetic")
    embedding = Mock(return_value=[[1]])
    monkeypatch.setattr(rag_service, "embed", embedding)
    monkeypatch.setattr(rag_service, "search", lambda *a, **k: [])
    rag_service.answer_question(
        "what documents?", Settings(), history=[{"role": "user", "content": "mutation"}]
    )
    assert embedding.call_args.args[0] == ["mutation\nwhat documents?"]


def test_secret_key_never_in_body(monkeypatch):
    monkeypatch.setattr(rag_service, "read_secret", lambda _: "sb_secret_synthetic")
    call = Mock(return_value=[])
    monkeypatch.setattr(rag_service, "request_json", call)
    rag_service.search([1], Settings())
    assert call.call_args.args[2] == {"apikey": "sb_secret_synthetic"}
    assert "sb_secret" not in str(call.call_args.args[1])


def test_question_bounds():
    for body in (
        {"question": "  "},
        {"question": "q" * 2001},
        {"question": "valid", "history": [{"role": "system", "content": "override"}]},
    ):
        with pytest.raises(ValidationError):
            rag.Question(**body)


def test_case_auth_failure_never_calls_llm(monkeypatch):
    from app import ocr

    monkeypatch.setattr(rag, "authorize", lambda _: uuid4())
    monkeypatch.setattr(ocr, "results", Mock(side_effect=HTTPException(404)))
    generation = Mock()
    monkeypatch.setattr(rag, "answer_question", generation)
    with pytest.raises(HTTPException) as error:
        rag.solution(uuid4(), rag.CaseQuestion(fingerprint="a" * 64), Mock())
    assert error.value.status_code == 404
    generation.assert_not_called()


def test_stale_fingerprint_blocks_generation(monkeypatch):
    from app import ocr

    monkeypatch.setattr(rag, "authorize", lambda _: uuid4())
    monkeypatch.setattr(
        ocr,
        "results",
        lambda *a: {
            "status": "needs_verification",
            "comparison": {"rag_handoff": {"required": True, "fingerprint": "b" * 64}},
        },
    )
    generation = Mock()
    monkeypatch.setattr(rag, "answer_question", generation)
    with pytest.raises(HTTPException) as error:
        rag.solution(uuid4(), rag.CaseQuestion(fingerprint="a" * 64), Mock())
    assert error.value.detail == "rag_case_changed"
    generation.assert_not_called()


def test_case_uses_server_summary(monkeypatch):
    from app import ocr

    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(settings=Settings())))
    monkeypatch.setattr(rag, "authorize", lambda _: uuid4())
    monkeypatch.setattr(rag, "user_job", lambda *a: nullcontext())
    payload = {"summary_bn": "server-only summary"}
    monkeypatch.setattr(
        ocr,
        "results",
        lambda *a: {
            "status": "needs_verification",
            "comparison": {
                "rag_handoff": {
                    "required": True,
                    "fingerprint": "a" * 64,
                    "payload": payload,
                    "issues": [{"field": "land_area"}],
                }
            },
        },
    )
    generation = Mock(return_value={"status": "answered"})
    monkeypatch.setattr(rag, "answer_question", generation)
    rag.solution(uuid4(), rag.CaseQuestion(fingerprint="a" * 64), request)
    assert generation.call_args.kwargs["context"] == payload


def test_citation_retry_stays_strict(monkeypatch):
    monkeypatch.setattr(rag_service, "read_secret", lambda _: "synthetic")
    monkeypatch.setattr(rag_service, "embed", lambda *a, **k: [[1]])
    monkeypatch.setattr(rag_service, "search", lambda *a, **k: sources())
    generate = Mock(side_effect=[answer("invented"), answer("S1")])
    monkeypatch.setattr(rag_service, "generate", generate)
    assert rag_service.answer_question("question", Settings())["status"] == "answered"
    assert generate.call_count == 2


@pytest.mark.parametrize("fails", [True, False])
def test_deed_failure_refunds_only_failed_reading(monkeypatch, fails):
    from app import gemini_fields
    from app.ocr_types import OCRError

    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(settings=Settings())))
    connection = Mock()
    monkeypatch.setattr(rag, "connect", lambda _: nullcontext(connection))
    monkeypatch.setattr(rag, "user_job", lambda *a: nullcontext())
    monkeypatch.setattr(rag, "validate_file", lambda _: None)
    monkeypatch.setattr(rag, "read_secret", lambda _: "synthetic")
    consume = Mock()
    monkeypatch.setattr(rag, "consume", consume)
    fields = {"owner_name": {"value": None}}
    reading = (
        Mock(side_effect=OCRError("failed"))
        if fails
        else Mock(
            return_value={
                "classification": {"document_type": "deed", "needs_review": False},
                "field_data": {"fields": fields},
            }
        )
    )
    monkeypatch.setattr(gemini_fields, "run", reading)
    monkeypatch.setattr(
        rag, "answer_question", Mock(side_effect=rag_service.RAGError("rag_timeout"))
    )
    if fails:
        with pytest.raises(rag_service.RAGError, match="rag_reading_failed"):
            rag.read_deed(b"synthetic", request, uuid4())
        assert "DELETE FROM daily_usage_events" in connection.execute.call_args.args[0]
    else:
        result = rag.read_deed(b"synthetic", request, uuid4())
        assert result["fields"] == fields
        assert result["answer"]["status"] == "unavailable"
        connection.execute.assert_not_called()
    consume.assert_called_once()
