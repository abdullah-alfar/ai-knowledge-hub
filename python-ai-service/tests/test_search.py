import json

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from ai_service.config import Settings
from ai_service.main import create_app
from ai_service.provider import OllamaEmbeddingProvider, ProviderError
from ai_service.search import SemanticSearchService
from ai_service.search_schemas import Document


@pytest.fixture
def harness():
    calls = []
    state = {"fail": False, "model": "nomic-embed-text", "dimensions": 2}
    settings = Settings(_env_file=None, embedding_model="nomic-embed-text")
    vectors = {"A": [1, 0], "B": [0, 1], "C": [-1, 0], "Q": [1, 0], "Tie": [1, 0]}

    def handler(request):
        body = json.loads(request.content)
        calls.append(body["input"])
        if state["fail"]:
            return httpx.Response(500, text="private provider failure")
        embedded = []
        for text in body["input"]:
            content = text.removeprefix("search_document: ").removeprefix("search_query: ")
            vector = vectors[content]
            embedded.append(vector if state["dimensions"] == 2 else vector + [0])
        return httpx.Response(200, json={"model": state["model"], "embeddings": embedded})

    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport) as client:
        service = SemanticSearchService(OllamaEmbeddingProvider(settings, client))
        yield service, calls, state, settings, transport


def documents():
    return [Document(id="a", text="A"), Document(id="b", text="B"), Document(id="c", text="C")]


def test_index_search_ranking_and_embedding_reuse(harness):
    service, calls, *_ = harness
    indexed = service.index(documents())
    assert indexed.count == 3
    assert indexed.metrics.embedded_texts == 3
    assert calls == [["search_document: A", "search_document: B", "search_document: C"]]
    for _ in range(2):
        result = service.search("Q")
        assert [hit.id for hit in result.results] == ["a", "b", "c"]
        assert [hit.text for hit in result.results] == ["A", "B", "C"]
        assert [hit.similarity for hit in result.results] == [1, 0, -1]
        assert [hit.rank for hit in result.results] == [1, 2, 3]
        assert result.metrics.embedded_texts == 1
        assert result.metrics.similarity_ms >= 0
        assert result.metrics.execution_ms >= result.metrics.similarity_ms
    assert calls[1:] == [["search_query: Q"], ["search_query: Q"]]
    reindexed = service.index(documents())
    assert reindexed.reused_documents == 3
    assert reindexed.metrics.embedded_texts == 0
    assert reindexed.metrics.embedding is None
    assert len(calls) == 3


@pytest.mark.parametrize(
    ("top_k", "threshold", "ids"),
    [(1, -1, ["a"]), (64, -1, ["a", "b", "c"]), (3, 0, ["a", "b"]), (3, 1, ["a"]), (2, 0.5, ["a"])],
)
def test_top_k_and_inclusive_threshold(harness, top_k, threshold, ids):
    service = harness[0]
    service.index(documents())
    assert [hit.id for hit in service.search("Q", top_k, threshold).results] == ids


def test_no_matches(harness):
    service = harness[0]
    service.index([Document(id="b", text="B")])
    assert service.search("Q", min_similarity=0.1).results == []


def test_ties_use_input_order(harness):
    service = harness[0]
    service.index([Document(id="tie", text="Tie"), Document(id="a", text="A")])
    assert [hit.id for hit in service.search("Q").results] == ["tie", "a"]


def test_configurable_defaults(harness):
    service, _, _, settings, _ = harness
    settings.search_top_k = 1
    settings.search_min_similarity = 0.5
    service.index(documents())
    result = service.search("Q")
    assert result.top_k == 1 and result.min_similarity == 0.5
    assert [hit.id for hit in result.results] == ["a"]


def test_empty_and_clear_never_embed(harness):
    service, calls, *_ = harness
    empty = service.search("Q")
    assert empty.results == [] and empty.model is None and empty.dimensions is None
    assert empty.metrics.embedded_texts == 0
    assert empty.metrics.embedding is None and empty.metrics.similarity_ms is None
    assert calls == []
    service.index(documents())
    assert service.clear() == 3
    assert service.clear() == 0
    assert service.list_documents().count == 0
    assert service.search("Q").results == []
    assert len(calls) == 1


def test_replacement_reuses_unchanged_embeds_changes_and_removes_omitted(harness):
    service, calls, *_ = harness
    service.index(documents())
    updated = service.index([Document(id="a", text="A"), Document(id="b", text="C")])
    assert updated.reused_documents == 1
    assert updated.metrics.embedded_texts == 1
    assert calls[-1] == ["search_document: C"]
    assert [(doc.id, doc.text) for doc in service.list_documents().documents] == [
        ("a", "A"),
        ("b", "C"),
    ]


def test_failed_replacement_keeps_existing_index(harness):
    service, _, state, *_ = harness
    service.index(documents())
    state["fail"] = True
    with pytest.raises(ProviderError):
        service.index([Document(id="new", text="A")])
    assert service.list_documents().count == 3
    state["fail"] = False
    assert service.search("Q").results[0].id == "a"


@pytest.mark.parametrize(("key", "value"), [("model", "other-model"), ("dimensions", 3)])
def test_incompatible_embedding_space(harness, key, value):
    service, _, state, *_ = harness
    service.index(documents())
    state[key] = value
    with pytest.raises(ProviderError, match="clear and rebuild"):
        service.search("Q")
    with pytest.raises(ProviderError, match="clear and rebuild"):
        service.index([Document(id="a", text="A"), Document(id="b", text="C")])
    assert service.list_documents().count == 3
    service.clear()
    service.index(documents())
    assert service.search("Q").results[0].id == "a"


def test_compare_is_symmetric_document_role_and_leaves_index_unchanged(harness):
    service, calls, *_ = harness
    assert service.compare("A", "C").similarity == -1
    assert service.compare("A", "A").similarity == 1
    assert calls[0] == ["search_document: A", "search_document: C"]
    assert service.list_documents().count == 0


@pytest.mark.parametrize(
    ("model", "document_prefix", "query_prefix", "expected"),
    [
        ("nomic-embed-text:latest", None, None, ("search_document: ", "search_query: ")),
        ("other", None, None, ("", "")),
        ("nomic-embed-text", "", "", ("", "")),
        ("other", "passage: ", "query: ", ("passage: ", "query: ")),
    ],
)
def test_prefix_configuration(model, document_prefix, query_prefix, expected):
    settings = Settings(
        _env_file=None,
        embedding_model=model,
        search_document_prefix=document_prefix,
        search_query_prefix=query_prefix,
    )
    with httpx.Client() as client:
        service = SemanticSearchService(OllamaEmbeddingProvider(settings, client))
        assert (service.document_prefix, service.query_prefix) == expected


def test_api_index_search_list_clear(harness):
    _, calls, _, settings, transport = harness
    with TestClient(create_app(settings, transport)) as client:
        assert client.post("/api/v1/search", json={"query": "Q"}).json()["results"] == []
        body = {"documents": [doc.model_dump() for doc in documents()]}
        indexed = client.post("/api/v1/documents", json=body)
        assert indexed.status_code == 200 and indexed.json()["count"] == 3
        listed = client.get("/api/v1/documents")
        assert listed.json()["documents"] == body["documents"]
        assert client.post("/api/v1/documents", json=body).json()["reused_documents"] == 3
        result = client.post("/api/v1/search", json={"query": "Q", "top_k": 1})
        assert result.status_code == 200
        assert result.json()["results"][0] == {"id": "a", "text": "A", "rank": 1, "similarity": 1}
        compared = client.post("/api/v1/similarity", json={"text_a": "A", "text_b": "C"})
        assert compared.status_code == 200 and compared.json()["similarity"] == -1
        assert client.delete("/api/v1/documents").json()["cleared_documents"] == 3
        assert client.get("/api/v1/documents").json()["count"] == 0
    assert len(calls) == 3
    # Separate app lifetimes own separate indexes.
    with TestClient(create_app(settings, transport)) as client:
        assert client.get("/api/v1/documents").json()["count"] == 0


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("search", {"query": " "}),
        ("search", {"query": "Q", "top_k": 0}),
        ("search", {"query": "Q", "top_k": 65}),
        ("search", {"query": "Q", "top_k": True}),
        ("search", {"query": "Q", "min_similarity": 1.1}),
        ("search", {"query": "Q", "min_similarity": "NaN"}),
        ("documents", {"documents": []}),
        ("documents", {"documents": [{"id": "a", "text": "A"}] * 2}),
        ("documents", {"documents": [{"id": " ", "text": "A"}]}),
        ("documents", {"documents": [{"id": "a", "text": " "}]}),
        ("similarity", {"text_a": "", "text_b": "A"}),
        ("similarity", {"text_a": "A", "text_b": "x" * 32000}),
        ("documents", {"documents": [{"id": "a", "text": "x" * 32000}]}),
    ],
)
def test_invalid_api_inputs(harness, path, body):
    _, calls, _, settings, transport = harness
    with TestClient(create_app(settings, transport)) as client:
        response = client.post(f"/api/v1/{path}", json=body)
        assert response.status_code == 422
    assert calls == []


def test_api_search_failure_preserves_index(harness):
    _, _, state, settings, transport = harness
    with TestClient(create_app(settings, transport)) as client:
        client.post(
            "/api/v1/documents", json={"documents": [doc.model_dump() for doc in documents()]}
        )
        state["fail"] = True
        response = client.post("/api/v1/search", json={"query": "Q"})
        assert response.status_code == 502
        assert "private" not in response.text
        assert client.get("/api/v1/documents").json()["count"] == 3


@pytest.mark.parametrize("options", [{"top_k": 0}, {"min_similarity": float("nan")}])
def test_standalone_search_validation(harness, options):
    with pytest.raises(ValidationError):
        harness[0].search("Q", **options)
