"""Algorithm tests and integration with real in-memory Qdrant; inference is mocked."""
# ruff: noqa: F811

from unittest.mock import Mock, patch

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from test_rag import harness, index  # noqa: F401, F811

# Reuse the existing fixture while preserving all Phase 4.5 tests.
from ai_service.main import create_app
from ai_service.qdrant_store import VectorStoreError
from ai_service.rag_schemas import RagRequest
from ai_service.reranker import CpuReranker
from ai_service.retrieval import bm25_search, reciprocal_rank_fusion, tokenize


def payload(key, text):
    return {"chunk_id": key, "text": text}


def test_tokens_identifiers_and_nonmatches():
    assert tokenize("EMPLOYEE_records NDMO-DQ-007, SQL; سياسة") == [
        "employee_records",
        "ndmo-dq-007",
        "sql",
        "سياسة",
    ]
    rows = [
        payload("b", "employee_records NDMO-DQ-007"),
        payload("a", "employee_records"),
        payload("c", "unrelated"),
    ]
    assert [h["chunk_id"] for h in bm25_search("NDMO-DQ-007", rows)] == ["b"]
    assert bm25_search("none", rows) == []
    assert bm25_search("", rows) == []
    assert bm25_search("x", []) == []
    assert bm25_search("x", [payload("a", "...")]) == []


def test_bm25_formula_ties_and_parameters():
    import math

    hits = bm25_search("x", [payload("b", "x"), payload("a", "x")])
    assert [h["chunk_id"] for h in hits] == ["a", "b"]
    assert hits[0]["bm25_score"] == pytest.approx(math.log1p(0.5 / 2.5))
    for k1, b in [(0, 0.5), (1, 2), (float("nan"), 0.5)]:
        with pytest.raises(ValueError):
            bm25_search("x", [], k1, b)


def test_rrf_math_duplicates_and_ties():
    lists = [
        [{"chunk_id": "b", "similarity": 0.8}, {"chunk_id": "b"}, {"chunk_id": "a"}],
        [{"chunk_id": "a", "bm25_score": 4}, {"chunk_id": "b"}, {"chunk_id": "c"}],
    ]
    hits = reciprocal_rank_fusion(lists)
    assert [h["chunk_id"] for h in hits] == ["a", "b", "c"]
    assert hits[0]["rrf_score"] == pytest.approx(1 / 61 + 1 / 62)
    assert hits[0]["bm25_score"] == 4 and hits[1]["similarity"] == 0.8
    assert hits[2]["rrf_score"] == pytest.approx(1 / 63)
    assert reciprocal_rank_fusion([]) == []
    with pytest.raises(ValueError):
        reciprocal_rank_fusion([], 0)


@pytest.mark.parametrize("strategy", ["semantic", "bm25", "hybrid"])
def test_authorization_all_stages_and_empty_scope(harness, strategy):
    service, calls, *_ = harness
    index(service, "Vacation policy NDMO-DQ-007", "owner", "HR")
    index(service, "Vacation private NDMO-DQ-007", "other", "HR")
    request = RagRequest(
        question="Vacation NDMO-DQ-007",
        retrieval_strategy=strategy,
        document_ids=["owner"],
        filters={"department": "HR"},
        min_similarity=-1,
    )
    result = service.preview(request)
    assert result.sources
    for hits in result.retrieval_stages.values():
        assert all(h["payload"]["document_id"] == "owner" for h in hits)
    empty = service.preview(request.model_copy(update={"document_ids": []}))
    assert not empty.sources and not any(empty.retrieval_stages.values())
    if strategy == "bm25":
        assert result.metrics.embedding_ms is None
        assert result.metrics.semantic_retrieval_ms is None
        assert result.sources[0].similarity is None


def test_keyword_sync_cache_update_delete_and_no_embedding(harness):
    service, calls, *_, client = harness
    index(service, "NDMO-DQ-007 employee_records", "db")
    req = RagRequest(question="employee_records", retrieval_strategy="bm25", min_similarity=1)
    before = len(calls)
    with patch.object(client, "scroll", wraps=client.scroll) as scroll:
        assert service.preview(req).sources
        count = scroll.call_count
        assert service.preview(req).sources
        assert scroll.call_count == count  # Cache reuse, no full scroll on each query.
    assert len(calls) == before  # No dimension probes or query embeddings.
    index(service, "MariaDB replacement", "db")
    assert not service.preview(req).sources
    assert service.preview(req.model_copy(update={"question": "replacement"})).sources
    service.chunks.delete("db")
    assert not service.preview(req.model_copy(update={"question": "replacement"})).sources


def test_optional_reranking_preserves_scores_and_bounds(harness):
    service, *_ = harness
    index(service, "Vacation first", "a")
    index(service, "Vacation second", "b")
    reranker = Mock()

    def rank(question, candidates):
        return (
            [{**h, "reranker_score": float(i)} for i, h in enumerate(reversed(candidates))],
            {"rerank_ms": 2.0, "reranker_load_ms": None},
        )

    reranker.rank.side_effect = rank
    service.retrieval.reranker = reranker
    req = RagRequest(
        question="Vacation",
        retrieval_strategy="hybrid",
        candidate_top_k=2,
        final_top_k=1,
        min_similarity=-1,
    )
    before = service.preview(req)
    reranker.rank.assert_not_called()
    after = service.preview(req.model_copy(update={"reranking_enabled": True}))
    assert len(after.sources) == 1 and after.metrics.candidate_count == 2
    assert after.sources[0].chunk_id != before.sources[0].chunk_id
    assert after.retrieval_stages["final"][0]["rrf_score"] > 0
    assert (
        service.configured(req.model_copy(update={"temperature": 0.2})).retrieval
        is service.retrieval
    )
    reranker.rank.side_effect = VectorStoreError("Unavailable", 503)
    with pytest.raises(VectorStoreError):
        service.preview(req.model_copy(update={"reranking_enabled": True}))


def test_cpu_reranker_inference_failures(harness):
    service, *_ = harness
    reranker = CpuReranker(service.settings)
    reranker.model = Mock()
    for scores in [[float("nan")], [], RuntimeError("private")]:
        reranker.model.predict.side_effect = scores if isinstance(scores, Exception) else None
        reranker.model.predict.return_value = scores
        with pytest.raises(VectorStoreError, match="inference failed"):
            reranker.rank("x", [{"chunk_id": "a", "payload": {"text": "x"}}])


def test_advanced_preview_api_and_invalid_params(harness):
    service, calls, _, transport, client = harness
    index(service, "Vacation NDMO-DQ-007")
    with TestClient(create_app(service.settings, transport, client)) as api:
        result = api.post(
            "/rag/preview", json={"question": "NDMO-DQ-007", "retrieval_strategy": "bm25"}
        )
        assert result.status_code == 200
        assert result.json()["retrieval_stages"]["bm25"]
        assert result.json()["metrics"]["generation_ms"] is None
        for params in [
            {"retrieval_strategy": "unknown"},
            {"bm25_b": 2},
            {"rrf_k": 0},
            {"candidate_top_k": 1, "final_top_k": 2},
            {"reranking_enabled": "yes"},
        ]:
            assert api.post("/rag/preview", json={"question": "x", **params}).status_code == 422
    with pytest.raises(ValidationError):
        RagRequest(question="x", candidate_top_k=2, top_k=3)


def test_reranker_raw_scores_pairs_batch_and_deterministic_ties(harness):
    service, *_ = harness
    ranker = CpuReranker(service.settings)
    ranker.model = Mock()
    ranker.model.predict.return_value = [-4.25, -4.25]
    candidates = [{"chunk_id": key, "payload": {"text": key}} for key in ["b", "a"]]
    hits, metrics = ranker.rank("question", candidates)
    assert [h["chunk_id"] for h in hits] == ["a", "b"]
    assert hits[0]["reranker_score"] == -4.25  # Raw logit, not a probability.
    ranker.model.predict.assert_called_once_with(
        [("question", "b"), ("question", "a")], batch_size=8, show_progress_bar=False
    )
    assert metrics["reranker_load_ms"] is None
    assert metrics["rerank_ms"] >= 0


def test_missing_optional_reranker_is_explicit(harness):
    service, *_ = harness
    with patch.dict("sys.modules", {"sentence_transformers": None}):
        with pytest.raises(VectorStoreError, match="model unavailable") as error:
            CpuReranker(service.settings).rank("x", [{"chunk_id": "a", "payload": {"text": "x"}}])
    assert error.value.status_code == 503


@pytest.mark.parametrize("strategy", ["semantic", "bm25", "hybrid"])
def test_metadata_and_ownership_applied_before_reranking(harness, strategy):
    service, *_ = harness
    index(service, "Vacation public", "owner", "HR")
    index(service, "Vacation private", "other", "HR")
    index(service, "Vacation different department", "it", "IT")
    ranker = Mock()

    def rank(question, candidates):
        assert candidates
        assert all(h["payload"]["document_id"] == "owner" for h in candidates)
        return candidates, {"rerank_ms": 0.1, "reranker_load_ms": None}

    ranker.rank.side_effect = rank
    service.retrieval.reranker = ranker
    request = RagRequest(
        question="Vacation",
        retrieval_strategy=strategy,
        document_ids=["owner", "it"],
        filters={"department": "HR"},
        reranking_enabled=True,
        min_similarity=-1,
    )
    assert service.preview(request).sources
    ranker.rank.assert_called_once()
