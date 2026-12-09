"""Automated tests: real qdrant-client local engine, mocked Ollama responses."""

import json
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from qdrant_client import QdrantClient, models
from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse

from ai_service.config import Settings
from ai_service.main import create_app
from ai_service.provider import OllamaEmbeddingProvider, ProviderError
from ai_service.qdrant_schemas import (
    PersistentDocument,
    PersistentIndexInput,
    PersistentSearchInput,
)
from ai_service.qdrant_store import QdrantDocumentService, VectorStoreError, point_id


@pytest.fixture
def harness():
    calls = []
    state = {"model": "nomic-embed-text", "dimensions": 2, "fail": False}
    settings = Settings(_env_file=None)

    def handler(request):
        body = json.loads(request.content)
        calls.append(body["input"])
        if state["fail"]:
            return httpx.Response(500)
        vectors = []
        for text in body["input"]:
            text = text.removeprefix("search_document: ").removeprefix("search_query: ")
            vector = {"A": [1, 0], "B": [0, 1], "C": [-0.8, 0.6], "Q": [1, 0]}.get(text, [1, 0])
            vectors.append(vector + [0] * (state["dimensions"] - 2))
        return httpx.Response(200, json={"model": state["model"], "embeddings": vectors})

    transport = httpx.MockTransport(handler)
    client = QdrantClient(":memory:")
    with httpx.Client(transport=transport) as http_client:
        provider = OllamaEmbeddingProvider(settings, http_client)
        yield QdrantDocumentService(provider, client), calls, state, settings, transport
    client.close()


def docs():
    return [
        PersistentDocument(id="a", text="A", metadata={"department": "HR", "category": "policy"}),
        PersistentDocument(id="b", text="B", metadata={"department": "IT", "category": "support"}),
        PersistentDocument(id="c", text="C", metadata={"department": "HR", "category": "policy"}),
    ]


def test_setup_cosine_dimensions_manifest_and_probe_metrics(harness):
    service, calls, *_ = harness
    info = service.collection_info()
    assert info["dimensions"] == 2
    assert info["distance"] == "Cosine"
    assert info["count"] == 0
    assert info["metrics"]["probe_embedded_texts"] == 1
    assert info["metrics"]["probe_embedding"]["execution_ms"] >= 0
    assert service.collection_info()["metrics"]["probe_embedding"] is None
    assert len(calls) == 1


@pytest.mark.parametrize("change", ["model", "dimension", "distance", "manifest", "prefix"])
def test_incompatible_collection_never_recreated(harness, change):
    service, calls, state, settings, _ = harness
    if change in ("distance", "manifest"):
        service.client.create_collection(
            service.collection,
            vectors_config=models.VectorParams(
                size=2,
                distance=models.Distance.DOT if change == "distance" else models.Distance.COSINE,
            ),
            metadata={
                "ai_knowledge_hub": {
                    "schema_version": 1,
                    "requested_model": settings.embedding_model,
                    "embedding_model": settings.embedding_model,
                    "dimensions": 2,
                    "document_prefix": "search_document: ",
                    "query_prefix": "search_query: ",
                }
            }
            if change == "distance"
            else {},
        )
    else:
        service.index(docs())
        if change == "model":
            settings.embedding_model = "another-model"
        elif change == "dimension":
            state["dimensions"] = 3
        else:
            settings.search_query_prefix = "different: "
        service = QdrantDocumentService(service.provider, service.client)
    with patch.object(
        service.client, "create_collection", wraps=service.client.create_collection
    ) as spy:
        with pytest.raises(VectorStoreError, match="Incompatible") as exc:
            service.collection_info()
        assert exc.value.status_code == 409
        spy.assert_not_called()
    assert service.client.collection_exists(service.collection)


def test_batch_upsert_reuse_metadata_update_text_update_and_delete(harness):
    service, calls, *_ = harness
    first = service.index(docs())
    assert first["metrics"]["embedded_texts"] == 3
    assert first["reused_embeddings"] == 0
    call_count = len(calls)
    assert service.index(docs())["reused_embeddings"] == 3
    assert len(calls) == call_count
    metadata_change = docs()[0].model_copy(update={"metadata": {"department": "IT"}})
    updated = service.index([metadata_change], require_existing=True)
    assert updated["metadata_updates"] == 1
    assert updated["metrics"]["embedding"] is None
    assert len(calls) == call_count
    assert service.get("a")["document"]["metadata"] == {"department": "IT"}
    changed_text = PersistentDocument(id="a", text="B")
    assert service.index([changed_text], require_existing=True)["metrics"]["embedded_texts"] == 1
    assert service.get("a")["document"]["text"] == "B"
    assert service.collection_info()["count"] == 3  # upsert does not replace the entire collection
    service.delete("a")
    assert service.collection_info()["count"] == 2
    for operation in (
        lambda: service.get("a"),
        lambda: service.delete("a"),
        lambda: service.index([changed_text], require_existing=True),
    ):
        with pytest.raises(VectorStoreError) as exc:
            operation()
        assert exc.value.status_code == 404


@pytest.mark.parametrize(
    ("parameters", "expected"),
    [
        ({}, ["a", "b", "c"]),
        ({"top_k": 1}, ["a"]),
        ({"min_similarity": 0.1}, ["a"]),
        ({"min_similarity": 1.0}, []),
        ({"filters": {"department": "HR"}}, ["a", "c"]),
        ({"filters": {"department": "HR", "category": "support"}}, []),
        ({"filters": {"category": "support"}}, ["b"]),
        ({"exact": True}, ["a", "b", "c"]),
    ],
)
def test_qdrant_ranks_filters_and_limits(harness, parameters, expected):
    service, calls, *_ = harness
    service.index(docs())
    before = len(calls)
    with patch.object(service.client, "query_points", wraps=service.client.query_points) as spy:
        result = service.search(PersistentSearchInput(query="Q", **parameters))
        assert [hit["id"] for hit in result["results"]] == expected
        assert [hit["rank"] for hit in result["results"]] == list(range(1, len(expected) + 1))
        assert spy.call_args.kwargs["with_vectors"] is False
        assert spy.call_args.kwargs["search_params"].exact == parameters.get("exact", False)
    assert len(calls) == before + 1
    assert calls[-1] == ["search_query: Q"]
    assert result["metrics"]["embedded_texts"] == 1


def test_empty_search_no_query_inference(harness):
    service, calls, *_ = harness
    result = service.search(PersistentSearchInput(query="Q"))
    assert result["results"] == []
    assert result["metrics"]["embedded_texts"] == 0
    assert result["metrics"]["probe_embedded_texts"] == 1
    assert len(calls) == 1


def test_pagination_no_duplicates(harness):
    service = harness[0]
    service.index(docs())
    found, offset = [], None
    while True:
        page = service.list_documents(limit=1, offset=offset)
        found += [doc["id"] for doc in page["documents"]]
        offset = page["next_offset"]
        if offset is None:
            break
    assert sorted(found) == ["a", "b", "c"]


def test_new_python_service_reuses_stored_embeddings(harness):
    service, calls, *_ = harness
    service.index(docs())
    replacement = QdrantDocumentService(service.provider, service.client)
    before = len(calls)
    result = replacement.index(docs())
    assert result["reused_embeddings"] == 3
    assert result["metrics"]["probe_embedded_texts"] == 1
    assert result["metrics"]["embedded_texts"] == 0
    assert len(calls) == before + 1  # compatibility probe only


@pytest.mark.parametrize("failure", ["connection", "timeout", "http"])
def test_connection_failures_safe_errors(harness, failure):
    service = harness[0]
    if failure == "http":
        error = UnexpectedResponse(503, "unavailable", b"private-secret", httpx.Headers())
        status = 502
    else:
        source = (
            httpx.ReadTimeout("private-secret")
            if failure == "timeout"
            else httpx.ConnectError("private-secret")
        )
        error = ResponseHandlingException(source)
        status = 504 if failure == "timeout" else 503
    with patch.object(service.client, "collection_exists", side_effect=error):
        with pytest.raises(VectorStoreError) as exc:
            service.collection_info()
    assert exc.value.status_code == status
    assert "private-secret" not in str(exc.value)


def test_embedding_failure_preserves_points(harness):
    service, _, state, *_ = harness
    service.index(docs())
    state["fail"] = True
    with pytest.raises(ProviderError):
        service.index([PersistentDocument(id="a", text="B")])
    assert service.get("a")["document"]["text"] == "A"


def test_changed_provider_space_is_rejected_before_write(harness):
    service, _, state, *_ = harness
    service.index(docs())
    state["model"] = "different-model"
    with pytest.raises(VectorStoreError, match="different embedding"):
        service.index([PersistentDocument(id="a", text="B")])
    assert service.get("a")["document"]["text"] == "A"


def test_foreign_payload_rejected(harness):
    service = harness[0]
    service.index(docs())
    service.client.overwrite_payload(service.collection, {"text": "foreign"}, [point_id("a")])
    with pytest.raises(VectorStoreError, match="payload"):
        service.get("a")


@pytest.mark.parametrize("metadata", [{"department": " "}, {"category": 5}, {"x": float("nan")}])
def test_invalid_metadata(metadata):
    with pytest.raises(ValidationError):
        PersistentDocument(id="a", text="A", metadata=metadata)


def test_duplicate_ids_invalid():
    with pytest.raises(ValidationError):
        PersistentIndexInput(documents=[docs()[0], docs()[0]])


def test_persistent_api_and_validation(harness):
    service, _, _, settings, transport = harness
    with TestClient(create_app(settings, transport, service.client)) as api:
        base = "/api/v1/qdrant"
        assert api.post(base + "/collection").status_code == 200
        assert (
            api.post(
                base + "/documents", json={"documents": [d.model_dump() for d in docs()]}
            ).status_code
            == 200
        )
        assert api.get(base + "/documents/a").json()["document"]["id"] == "a"
        assert api.get(base + "/documents?limit=1").json()["next_offset"]
        assert api.get(base + "/documents?offset=bad").status_code == 422
        assert api.get(base + "/documents?limit=0").status_code == 422
        assert api.put(base + "/documents/a", json=docs()[1].model_dump()).status_code == 422
        assert api.put(base + "/documents/a", json=docs()[0].model_dump()).status_code == 200
        result = api.post(base + "/search", json={"query": "Q", "filters": {"department": "HR"}})
        assert [hit["id"] for hit in result.json()["results"]] == ["a", "c"]
        assert (
            api.post(
                base + "/search", json={"query": "Q", "filters": {"department": " "}}
            ).status_code
            == 422
        )
        assert api.delete(base + "/documents/a").status_code == 200
        assert api.get(base + "/documents/a").status_code == 404
        assert api.get(base + "/collection").json()["count"] == 2
        with patch.object(
            service.client,
            "collection_exists",
            side_effect=ResponseHandlingException(httpx.ConnectError("offline")),
        ):
            assert api.get(base + "/collection").status_code == 503
            assert api.get("/health").status_code == 200


def test_document_allowlist_filters_inside_qdrant_and_empty_skips_query_embedding(harness):
    service, calls, *_ = harness
    service.index(docs())
    result = service.search(PersistentSearchInput(query="Q", document_ids=["b"], top_k=10))
    assert [hit["id"] for hit in result["results"]] == ["b"]
    before = len(calls)
    result = service.search(PersistentSearchInput(query="Q", document_ids=[]))
    assert result["results"] == []
    assert len(calls) == before
    result = service.search(PersistentSearchInput(query="Q", document_ids=["b"], document_id="a"))
    assert result["results"] == []
    result = service.search(
        PersistentSearchInput(query="Q", document_ids=["a", "b"], filters={"department": "HR"})
    )
    assert [hit["id"] for hit in result["results"]] == ["a"]
