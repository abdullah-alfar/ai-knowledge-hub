"""Synthetic vectors are restricted to tests; no model/network is needed here."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from ai_service.config import Settings
from ai_service.main import create_app
from ai_service.provider import OllamaEmbeddingProvider, ProviderError


@pytest.fixture
def settings():
    return Settings(
        _env_file=None,
        ollama_base_url="http://ollama.test:11434",
        embedding_model="test-embedding-model",
        request_timeout_seconds=7,
        ollama_num_gpu=0,
    )


def payload(vectors=None):
    return {
        "model": "test-embedding-model:latest",
        "embeddings": [[0.25, -0.5, 0.75]] if vectors is None else vectors,
        "total_duration": 900_000,
        "load_duration": 100_000,
        "prompt_eval_count": 3,
    }


def test_single_and_actual_local_timer(settings):
    def handler(request):
        assert str(request.url) == "http://ollama.test:11434/api/embed"
        assert json.loads(request.content) == {
            "model": "test-embedding-model",
            "input": ["Hello"],
            "truncate": False,
            "options": {"num_gpu": 0},
        }
        assert request.extensions["timeout"]["read"] == 7
        return httpx.Response(200, json=payload())

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = OllamaEmbeddingProvider(settings, client).embed("Hello")
    assert result.vector == [0.25, -0.5, 0.75]
    assert result.dimensions == 3
    assert result.model == "test-embedding-model:latest"
    assert result.metrics.execution_ms > 0
    assert result.metrics.ollama_total_duration_ns == 900_000
    assert result.metrics.ollama_load_duration_ns == 100_000
    assert result.metrics.ollama_prompt_eval_count == 3


def test_batch_is_one_request_and_preserves_order(settings):
    calls = []
    vectors = [[1.0, 2.0], [-3.0, 4.0]]

    def handler(request):
        calls.append(json.loads(request.content))
        return httpx.Response(200, json=payload(vectors))

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = OllamaEmbeddingProvider(settings, client).embed_batch(["First", "Second"])
    assert len(calls) == 1
    assert calls[0]["input"] == ["First", "Second"]
    assert result.vectors == vectors
    assert result.dimensions == 2


@pytest.mark.parametrize("texts", [[], [""], [" \n"], ["ok", ""], [3], ["x"] * 65, ["x" * 32001]])
def test_invalid_standalone_inputs_never_call_provider(settings, texts):
    def handler(request):
        pytest.fail("Invalid input must fail before the network call")

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(ValidationError):
            OllamaEmbeddingProvider(settings, client).embed_batch(texts)


@pytest.mark.parametrize("text", ["", " \t", 12, None])
def test_invalid_single_inputs(settings, text):
    with httpx.Client() as client:
        with pytest.raises(ValidationError):
            OllamaEmbeddingProvider(settings, client).embed(text)


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"model": "m", "embeddings": []},
        payload([[]]),
        payload([[0.0, 0.0]]),
        payload([[True, 1.0]]),
        payload([["0.1", 1.0]]),
        payload([[None, 1.0]]),
        payload([[1.0], [1.0, 2.0]]),
        payload([[1.0], [2.0]]),  # Two vectors for one input.
        {**payload(), "model": " "},
        {**payload(), "total_duration": -1},
        {**payload(), "load_duration": "100"},
        {**payload(), "prompt_eval_count": True},
    ],
)
def test_invalid_provider_responses(settings, body):
    with httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json=body))
    ) as client:
        with pytest.raises(ProviderError):
            OllamaEmbeddingProvider(settings, client).embed("hello")


@pytest.mark.parametrize("number", ["NaN", "Infinity", "-Infinity"])
def test_nonfinite_vectors(settings, number):
    raw = '{"model":"m","embeddings":[[' + number + ",1.0]]}"
    with httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, text=raw))
    ) as client:
        with pytest.raises(ProviderError):
            OllamaEmbeddingProvider(settings, client).embed("hello")


def test_missing_provider_metrics_stay_null(settings):
    body = {"model": "m", "embeddings": [[1.0, -1.0]]}
    with httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json=body))
    ) as client:
        result = OllamaEmbeddingProvider(settings, client).embed("hello")
    assert result.metrics.ollama_total_duration_ns is None
    assert result.metrics.ollama_load_duration_ns is None
    assert result.metrics.ollama_prompt_eval_count is None


@pytest.mark.parametrize("path", ["/api/v1/embeddings", "/api/v1/embeddings/batch"])
def test_api_success(settings, path):
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=payload()))
    with TestClient(create_app(settings, transport)) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["check"] == "liveness"
        body = {"text": "hello"} if path.endswith("embeddings") else {"texts": ["hello"]}
        response = client.post(path, json=body)
    assert response.status_code == 200
    assert response.json()["dimensions"] == 3
    assert response.json()["metrics"]["execution_ms"] > 0
    key = "vector" if path.endswith("embeddings") else "vectors"
    assert key in response.json()


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/api/v1/embeddings", {"text": " "}),
        ("/api/v1/embeddings", {"text": 4}),
        ("/api/v1/embeddings", {}),
        ("/api/v1/embeddings", {"text": "ok", "unexpected": 1}),
        ("/api/v1/embeddings/batch", {"texts": []}),
        ("/api/v1/embeddings/batch", {"texts": ["ok", ""]}),
        ("/api/v1/embeddings/batch", {"texts": "hello"}),
    ],
)
def test_api_input_validation(settings, path, body):
    def handler(request):
        pytest.fail("Invalid API inputs must not call Ollama")

    with TestClient(create_app(settings, httpx.MockTransport(handler))) as client:
        assert client.post(path, json=body).status_code == 422


@pytest.mark.parametrize(
    ("failure", "status"),
    [
        (httpx.ReadTimeout("sensitive timeout details"), 504),
        (httpx.ConnectError("sensitive network details"), 503),
        (400, 502),
        (404, 502),
        (500, 502),
        ("invalid-json", 502),
        ("invalid-vector", 502),
    ],
)
@pytest.mark.parametrize("path", ["/api/v1/embeddings", "/api/v1/embeddings/batch"])
def test_failures_surface_safely_in_api(settings, failure, status, path):
    def handler(request):
        if isinstance(failure, Exception):
            raise failure
        if failure == "invalid-json":
            return httpx.Response(200, text="not JSON")
        if failure == "invalid-vector":
            return httpx.Response(200, json=payload([[]]))
        return httpx.Response(failure, text="sensitive upstream details")

    with TestClient(create_app(settings, httpx.MockTransport(handler))) as client:
        body = {"text": "hi"} if path.endswith("embeddings") else {"texts": ["hi"]}
        response = client.post(path, json=body)
    assert response.status_code == status
    assert "detail" in response.json()
    assert "sensitive" not in response.text


@pytest.mark.parametrize(
    "overrides",
    [
        {"request_timeout_seconds": 0},
        {"request_timeout_seconds": float("inf")},
        {"embedding_model": " "},
        {"ollama_base_url": "not-a-url"},
        {"ollama_num_gpu": -1},
    ],
)
def test_invalid_settings(overrides):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **overrides)
