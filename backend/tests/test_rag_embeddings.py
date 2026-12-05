import math

import httpx
import pytest

from app.rag_embeddings import DIMENSIONS, embed, normalize


def test_normalization():
    assert math.isclose(sum(v * v for v in normalize([2.0] * DIMENSIONS)), 1)
    for values in ([0.0] * DIMENSIONS, [float("nan")] * DIMENSIONS, [1.0]):
        with pytest.raises(ValueError):
            normalize(values)


def test_dedicated_key_and_task(tmp_path):
    key = tmp_path / "key.txt"
    key.write_text("synthetic-rag-key")

    def handle(request):
        import json

        body = json.loads(request.content)
        assert request.headers["x-goog-api-key"] == "synthetic-rag-key"
        assert body["requests"][0]["taskType"] == "RETRIEVAL_QUERY"
        assert body["requests"][0]["outputDimensionality"] == DIMENSIONS
        return httpx.Response(200, json={"embeddings": [{"values": [1.0] * DIMENSIONS}]})

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        assert len(embed(["question"], key, query=True, client=client)[0]) == DIMENSIONS


def test_provider_error_does_not_expose_body(tmp_path):
    key = tmp_path / "key.txt"
    key.write_text("synthetic-rag-key")
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(403, json={"error": "private provider detail"})
        )
    ) as client:
        with pytest.raises(RuntimeError, match="HTTP 403") as error:
            embed(["question"], key, client=client)
    assert "private" not in str(error.value)
