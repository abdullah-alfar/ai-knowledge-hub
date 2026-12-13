"""Visible lexical scoring, rank fusion and candidate orchestration. No AI frameworks."""

import math
import re
from collections import Counter
from time import perf_counter

from ai_service.qdrant_schemas import PersistentSearchInput
from ai_service.search import SearchInputError


def tokenize(text):
    """Casefold; preserve identifiers such as employee_records and NDMO-DQ-007."""
    return re.findall(r"[^\W_]+(?:[_-][^\W_]+)*", text.casefold())


def bm25_search(query, payloads, k1=1.5, b=0.75, top_k=20):
    if not math.isfinite(k1) or k1 <= 0 or not math.isfinite(b) or not 0 <= b <= 1:
        raise ValueError("BM25 requires finite k1 > 0 and 0 <= b <= 1")
    terms = sorted(set(tokenize(query)))
    corpus = [(p, Counter(tokenize(p["text"]))) for p in payloads]
    if not corpus or not terms:
        return []
    average = sum(sum(tf.values()) for _, tf in corpus) / len(corpus)
    frequency = Counter(term for _, tf in corpus for term in terms if term in tf)
    hits = []
    for payload, tf in corpus:
        score = 0.0
        length = sum(tf.values())
        for term in terms:
            count = tf[term]
            if count:
                idf = math.log1p((len(corpus) - frequency[term] + 0.5) / (frequency[term] + 0.5))
                score += idf * count * (k1 + 1) / (count + k1 * (1 - b + b * length / average))
        if score > 0:
            hits.append(
                {
                    "chunk_id": payload["chunk_id"],
                    "payload": payload,
                    "text": payload["text"],
                    "similarity": None,
                    "bm25_score": score,
                }
            )
    hits.sort(key=lambda hit: (-hit["bm25_score"], hit["chunk_id"]))
    return [{**hit, "bm25_rank": rank, "rank": rank} for rank, hit in enumerate(hits[:top_k], 1)]


def reciprocal_rank_fusion(lists, k=60):
    """One contribution per chunk per input list; ties use stable chunk IDs."""
    if isinstance(k, bool) or not isinstance(k, int) or k < 1:
        raise ValueError("RRF k must be a positive integer")
    merged = {}
    for hits in lists:
        seen = set()
        rank = 0
        for hit in hits:
            key = hit["chunk_id"]
            if key in seen:
                continue
            seen.add(key)
            rank += 1
            if key not in merged:
                merged[key] = {**hit, "rrf_score": 0.0}
            item = merged[key]
            for field in ("similarity", "semantic_rank", "bm25_score", "bm25_rank"):
                if hit.get(field) is not None:
                    item[field] = hit[field]
            item["rrf_score"] += 1 / (k + rank)
    ordered = sorted(merged.values(), key=lambda hit: (-hit["rrf_score"], hit["chunk_id"]))
    return [{**hit, "rank": rank} for rank, hit in enumerate(ordered, 1)]


def allowed_payload(payload, request):
    identifier = payload["document_id"]
    return (
        (request.document_ids is None or identifier in request.document_ids)
        and (request.document_id is None or identifier == request.document_id)
        and all(
            payload.get("metadata", {}).get(k) == v
            for k, v in request.filters.model_dump(exclude_none=True).items()
        )
    )


class RetrievalService:
    def __init__(self, chunks, reranker=None):
        self.chunks = chunks
        self.settings = chunks.settings
        self.reranker = reranker

    def retrieve(self, request, query_embedding=None):
        start = perf_counter()
        strategy = request.retrieval_strategy
        final_k = request.final_top_k or request.top_k or self.settings.rag_top_k
        candidate_k = request.candidate_top_k or max(self.settings.candidate_top_k, final_k)
        if candidate_k < final_k:
            raise SearchInputError("candidate_top_k must be at least final_top_k (or top_k).")
        semantic, lexical, fused = [], [], []
        timings = dict.fromkeys(
            (
                "embedding_ms",
                "semantic_retrieval_ms",
                "bm25_ms",
                "rrf_ms",
                "rerank_ms",
                "reranker_load_ms",
            )
        )
        raw_metrics = {}
        if request.document_ids == []:
            return {
                "results": [],
                "stages": {
                    key: []
                    for key in ("semantic", "bm25", "rrf", "candidates", "reranked", "final")
                },
                "metrics": {
                    **timings,
                    "total_retrieval_ms": (perf_counter() - start) * 1000,
                    "retrieval_strategy": strategy,
                    "candidate_count": 0,
                    "final_selected_count": 0,
                    "embedded_texts": 0,
                    "embedding_calls": 0,
                },
            }
        if strategy in {"semantic", "hybrid"}:
            search_input = PersistentSearchInput(
                query=request.question,
                top_k=candidate_k,
                min_similarity=(
                    request.min_similarity
                    if request.min_similarity is not None
                    else self.settings.rag_min_similarity
                ),
                filters=request.filters,
                document_id=request.document_id,
                document_ids=request.document_ids,
            )
            response = (
                self.chunks.search(search_input, query_embedding=query_embedding)
                if query_embedding is not None
                else self.chunks.search(search_input)
            )
            raw_metrics = response["metrics"]
            embedding = raw_metrics.get("embedding")
            timings["embedding_ms"] = embedding["execution_ms"] if embedding else None
            timings["semantic_retrieval_ms"] = raw_metrics["qdrant_ms"]
            semantic = [{**hit, "semantic_rank": hit["rank"]} for hit in response["results"]]
        if strategy in {"bm25", "hybrid"}:
            before = perf_counter()
            # Filter before computing corpus statistics, scores or ranks.
            payloads = [p for p in self.chunks.lexical_payloads() if allowed_payload(p, request)]
            lexical = bm25_search(
                request.question,
                payloads,
                request.bm25_k1 or self.settings.bm25_k1,
                request.bm25_b if request.bm25_b is not None else self.settings.bm25_b,
                candidate_k,
            )
            timings["bm25_ms"] = (perf_counter() - before) * 1000
        if strategy == "hybrid":
            before = perf_counter()
            fused = reciprocal_rank_fusion(
                [semantic, lexical], request.rrf_k or self.settings.rrf_k
            )
            timings["rrf_ms"] = (perf_counter() - before) * 1000
        candidates = fused if strategy == "hybrid" else lexical if strategy == "bm25" else semantic
        candidates = [
            {**hit, "original_rank": rank} for rank, hit in enumerate(candidates[:candidate_k], 1)
        ]
        enabled = (
            request.reranking_enabled
            if request.reranking_enabled is not None
            else self.settings.reranking_enabled
        )
        reranked = []
        if enabled and candidates:
            if self.reranker is None:
                from ai_service.reranker import CpuReranker

                self.reranker = CpuReranker(self.settings)
            reranked, rerank_metrics = self.reranker.rank(request.question, candidates)
            timings.update(rerank_metrics)
        final = [
            {**hit, "final_rank": rank, "rank": rank}
            for rank, hit in enumerate((reranked if reranked else candidates)[:final_k], 1)
        ]
        timings["total_retrieval_ms"] = (perf_counter() - start) * 1000
        return {
            "results": final,
            "stages": {
                "semantic": semantic,
                "bm25": lexical,
                "rrf": fused,
                "candidates": candidates,
                "reranked": reranked,
                "final": final,
            },
            "metrics": {
                **raw_metrics,
                "embedding_calls": int(bool(raw_metrics.get("embedded_texts", 0))),
                "compatibility_probe_embedded_texts": raw_metrics.get("probe_embedded_texts", 0),
                **timings,
                "retrieval_strategy": strategy,
                "candidate_count": len(candidates),
                "final_selected_count": len(final),
            },
        }
