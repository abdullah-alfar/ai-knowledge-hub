"""Reuse single-query retrieval, batch embeddings, then fuse and rerank once."""

from time import perf_counter

from ai_service.query_optimization import model_gate
from ai_service.retrieval import reciprocal_rank_fusion
from ai_service.schemas import SingleEmbedding
from ai_service.search import SearchInputError, prefixed_text


def retrieve_queries(retrieval, request, queries):
    if len(queries) == 1 and queries[0] == request.question:
        result = retrieval.retrieve(request)
        result["per_query"] = [
            {
                "query": queries[0],
                "results": result["results"],
                "stages": result["stages"],
                "metrics": result["metrics"],
            }
        ]
        return result
    settings = retrieval.settings
    final_k = request.final_top_k or request.top_k or settings.rag_top_k
    candidate_k = request.candidate_top_k or max(settings.candidate_top_k, final_k)
    if candidate_k > settings.optimization_max_candidates:
        raise SearchInputError("candidate_top_k exceeds optimization_max_candidates")
    start = perf_counter()
    embeddings = [None] * len(queries)
    batch_metrics = []
    if request.retrieval_strategy != "bm25" and request.document_ids != []:
        size = settings.optimization_batch_size
        for offset in range(0, len(queries), size):
            texts = [
                prefixed_text(retrieval.chunks.query_prefix, q)
                for q in queries[offset : offset + size]
            ]
            with model_gate(settings):
                batch = retrieval.chunks.provider.embed_batch(texts)
            batch_metrics.append(batch.metrics.model_dump())
            for index, vector in enumerate(batch.vectors, offset):
                embeddings[index] = SingleEmbedding(
                    model=batch.model,
                    dimensions=batch.dimensions,
                    vector=vector,
                    metrics=batch.metrics,
                )
    per_query = []
    for query, embedding in zip(queries, embeddings, strict=True):
        scoped = request.model_copy(
            update={
                "question": query,
                "reranking_enabled": False,
                "candidate_top_k": candidate_k,
                "final_top_k": candidate_k,
            }
        )
        result = retrieval.retrieve(scoped, query_embedding=embedding)
        per_query.append(
            {
                "query": query,
                "results": result["results"],
                "stages": result["stages"],
                "metrics": result["metrics"],
            }
        )
    before = perf_counter()
    fused = reciprocal_rank_fusion(
        [p["results"] for p in per_query], request.rrf_k or settings.rrf_k
    )
    fusion_ms = (perf_counter() - before) * 1000
    candidates = [{**hit, "original_rank": rank} for rank, hit in enumerate(fused[:candidate_k], 1)]
    reranked, rerank_metrics = [], {}
    enabled = request.reranking_enabled
    if enabled is None:
        enabled = settings.reranking_enabled
    if enabled and candidates:
        if retrieval.reranker is None:
            from ai_service.reranker import CpuReranker

            retrieval.reranker = CpuReranker(settings)
        reranked, rerank_metrics = retrieval.reranker.rank(request.question, candidates)
    final = [
        {**hit, "rank": rank, "final_rank": rank}
        for rank, hit in enumerate((reranked or candidates)[:final_k], 1)
    ]
    timings = {}
    for key in ("semantic_retrieval_ms", "bm25_ms", "rrf_ms"):
        values = [p["metrics"].get(key) for p in per_query]
        timings[key] = (
            sum(v for v in values if v is not None) if any(v is not None for v in values) else None
        )
    timings["rrf_ms"] = (timings["rrf_ms"] or 0) + fusion_ms
    return {
        "results": final,
        "original_query_vector": next(
            (
                e.vector
                for q, e in zip(queries, embeddings, strict=True)
                if q == request.question and e is not None
            ),
            None,
        ),
        "per_query": per_query,
        "stages": {
            "semantic": [],
            "bm25": [],
            "rrf": fused[:candidate_k],
            "candidates": candidates,
            "reranked": reranked,
            "final": final,
        },
        "metrics": {
            **timings,
            "rerank_ms": None,
            "reranker_load_ms": None,
            **rerank_metrics,
            "embedding_ms": sum(m["execution_ms"] for m in batch_metrics)
            if batch_metrics
            else None,
            "embedding_batches": batch_metrics,
            "embedding_calls": len(batch_metrics),
            "embedded_texts": sum(e is not None for e in embeddings),
            "compatibility_probe_embedded_texts": sum(
                p["metrics"].get("compatibility_probe_embedded_texts", 0) for p in per_query
            ),
            "compatibility_probe_metrics": [p["metrics"].get("probe_embedding") for p in per_query],
            "total_retrieval_ms": (perf_counter() - start) * 1000,
            "retrieval_strategy": request.retrieval_strategy,
            "candidate_count": len(candidates),
            "final_selected_count": len(final),
            "duplicate_chunks": sum(len(p["results"]) for p in per_query) - len(fused),
        },
    }
