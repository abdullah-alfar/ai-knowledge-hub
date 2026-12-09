"""Authentication is checked before parsing bodies or executing AI operations."""

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from ai_service.config import Settings
from ai_service.main import create_app
from ai_service.rag_schemas import RagRequest


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/embeddings",
        "/api/v1/embeddings/batch",
        "/api/v1/search",
        "/api/v1/chunks/documents",
        "/rag/ask",
        "/rag/preview",
    ],
)
@pytest.mark.parametrize("authorization", [None, "Bearer wrong-key", "test-key"])
def test_internal_credentials_rejected_before_execution(path, authorization):
    calls = []

    def handler(request):
        calls.append(request)
        raise AssertionError("Unauthorized request must never invoke Ollama")

    app = create_app(
        Settings(_env_file=None, ai_service_api_key="test-key"),
        transport=httpx.MockTransport(handler),
    )
    with TestClient(app) as client:
        headers = {} if authorization is None else {"Authorization": authorization}
        result = client.post(path, content=b"malformed", headers=headers)
        assert result.status_code == 401
        assert "test-key" not in result.text
        assert result.headers["www-authenticate"] == "Bearer"
        assert client.get("/health").status_code == 200
    assert not calls


def test_valid_key_reaches_validation_and_docs_are_protected():
    app = create_app(Settings(_env_file=None, ai_service_api_key="test-key"))
    with TestClient(app) as client:
        assert client.post("/api/v1/embeddings", json={}).status_code == 401
        assert (
            client.post(
                "/api/v1/embeddings", json={}, headers={"Authorization": "Bearer test-key"}
            ).status_code
            == 422
        )
        assert client.get("/openapi.json").status_code == 401
        assert (
            client.get("/openapi.json", headers={"Authorization": "Bearer test-key"}).status_code
            == 200
        )


@pytest.mark.parametrize("environment", ["production", "staging"])
def test_deployed_environment_requires_key(environment):
    with pytest.raises(ValidationError, match="AI_SERVICE_API_KEY"):
        Settings(_env_file=None, app_environment=environment)
    Settings(_env_file=None, app_environment=environment, ai_service_api_key="configured-key")


@pytest.mark.parametrize("ids", [[" "], ["x" * 129], [42], ["a"] * 1001])
def test_invalid_allowlists_rejected(ids):
    with pytest.raises(ValidationError):
        RagRequest(question="What?", document_ids=ids)


def test_empty_allowlist_is_preserved():
    assert RagRequest(question="What?", document_ids=[]).document_ids == []
