"""Dashboard probes never infer, and generation overrides are validated per request."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from ai_service.config import Settings
from ai_service.llm_provider import OllamaLLMProvider
from ai_service.main import create_app
from ai_service.rag_schemas import RagRequest
from ai_service.rag_service import RagService
from ai_service.search import SearchInputError


def test_private_status_checks_are_read_only_and_safe():
    calls = []

    def handler(request):
        calls.append(request)
        assert request.method == "GET"
        if request.url.path == "/api/tags":
            return httpx.Response(
                200, json={"models": [{"name": "nomic-embed-text:latest"}, {"name": "qwen2.5:3b"}]}
            )
        if request.url.path == "/collections":
            return httpx.Response(200, json={"result": {"collections": []}})
        return httpx.Response(
            200, json={"result": {"config": {"params": {"vectors": {"size": 768}}}}}
        )

    settings = Settings(_env_file=None, ai_service_api_key="private-secret")
    with TestClient(create_app(settings, transport=httpx.MockTransport(handler))) as client:
        assert client.get("/internal/dashboard").status_code == 401
        response = client.get(
            "/internal/dashboard", headers={"Authorization": "Bearer private-secret"}
        )
        assert response.status_code == 200
        assert response.json()["services"] == {"python": True, "ollama": True, "qdrant": True}
        assert response.json()["dimensions"] == 768
        assert "private-secret" not in response.text
        assert "http://" not in response.text
        assert len(calls) == 3


def test_unavailable_status_does_not_invent_dimensions():
    def handler(request):
        raise httpx.ConnectError("private location", request=request)

    with TestClient(
        create_app(Settings(_env_file=None), transport=httpx.MockTransport(handler))
    ) as client:
        data = client.get("/internal/dashboard").json()
        assert data["services"] == {"python": True, "ollama": False, "qdrant": False}
        assert data["dimensions"] is None


def test_request_generation_options_are_forwarded_without_mutating_defaults():
    bodies = []

    def handler(request):
        bodies.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "done": True,
                "model": "qwen2.5:3b",
                "message": {
                    "role": "assistant",
                    "content": '{"status":"insufficient_context","answer":"No context"}',
                },
                "prompt_eval_count": 1,
                "eval_count": 2,
            },
        )

    settings = Settings(_env_file=None)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        service = RagService(None, OllamaLLMProvider(settings, client))
        configured = service.configured(
            RagRequest(question="Options?", temperature=0.25, top_p=0.8, max_output_tokens=250)
        )
        assert configured.settings.generation_temperature == 0.25
        assert configured.settings.generation_top_p == 0.8
        assert configured.settings.generation_max_output_tokens == 250
        assert service.settings.generation_max_output_tokens == 500
        configured.llm.generate([{"role": "user", "content": "Options?"}])
        assert bodies[0]["options"]["temperature"] == 0.25
        assert bodies[0]["options"]["top_p"] == 0.8
        assert bodies[0]["options"]["num_predict"] == 250
        with pytest.raises(SearchInputError):
            service.configured(RagRequest(question="Oversized?", max_output_tokens=32767))
