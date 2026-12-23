"""Sequential benchmark over the existing RagService.ask(); no reimplemented RAG stages."""

import json
import platform
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter

from ai_service.evaluation import metrics as m
from ai_service.evaluation.dataset import (
    CORPUS_DIRECTORY,
    DATASET_PATH,
    corpus_sha256,
    resolve_evidence,
    sha256_file,
)
from ai_service.evaluation.diagnosis import STAGES, diagnose
from ai_service.evaluation.storage import new_run_id, run_path, write_json_atomic
from ai_service.prompt_builder import PROMPT_VERSION
from ai_service.query_rewriter import PROMPT_VERSION as OPTIMIZATION_PROMPT_VERSION
from ai_service.rag_schemas import RagRequest

SCHEMA_VERSION = "evaluation-run/1"
COLLECTION_PREFIX = "phase_4_7_3_evaluation"
DEFAULT_COLLECTION = COLLECTION_PREFIX
CHUNKING = {"chunk_size": 300, "chunk_overlap": 0, "chunking_strategy": "recursive"}
OFF = {
    "reranking_enabled": False,
    "query_rewriting_enabled": False,
    "multi_query_enabled": False,
    "context_compression_enabled": False,
}
# Fixed before any run; identical for every configuration. Not tuned on results.
SHARED_REQUEST = {
    "candidate_top_k": 20,
    "final_top_k": 5,
    "min_similarity": -1.0,
    "max_context_tokens": 2000,
    "query_count": 3,
    "compression_min_similarity": 0.35,
    "compression_target_ratio": 0.6,
    "compression_min_sentences": 2,
}
CONFIGURATIONS = {
    "semantic": ("Semantic", {"retrieval_strategy": "semantic"}),
    "bm25": ("BM25", {"retrieval_strategy": "bm25"}),
    "hybrid": ("Hybrid (baseline)", {"retrieval_strategy": "hybrid"}),
    "hybrid_rerank": (
        "Hybrid + reranking",
        {"retrieval_strategy": "hybrid", "reranking_enabled": True},
    ),
    "hybrid_rewrite": (
        "Hybrid + query rewriting",
        {"retrieval_strategy": "hybrid", "query_rewriting_enabled": True},
    ),
    "hybrid_multi_query": (
        "Hybrid + multi-query",
        {"retrieval_strategy": "hybrid", "multi_query_enabled": True},
    ),
    "hybrid_compression": (
        "Hybrid + compression",
        {"retrieval_strategy": "hybrid", "context_compression_enabled": True},
    ),
    "hybrid_all": (
        "Hybrid + all optimizations",
        {
            "retrieval_strategy": "hybrid",
            "reranking_enabled": True,
            "query_rewriting_enabled": True,
            "multi_query_enabled": True,
            "context_compression_enabled": True,
        },
    ),
}
WARMUP_QUESTION = "What is the purpose of the Kestrel Bay Systems annual leave policy?"


def build_request(config: str, question: str, document_ids: list[str]) -> RagRequest:
    overrides = CONFIGURATIONS[config][1]
    return RagRequest(
        question=question, document_ids=document_ids, **{**SHARED_REQUEST, **OFF, **overrides}
    )


def _raw_answer(response) -> str | None:
    """The model's own answer text, even when citation validation rejected it."""
    if response.generated_output:
        try:
            value = json.loads(response.generated_output).get("answer")
            if isinstance(value, str):
                return value
        except (ValueError, AttributeError):
            pass
    return response.answer


def _stage_timings(response) -> dict:
    metrics = response.metrics
    return {
        "optimization_ms": response.query_optimization.get("execution_ms"),
        "embedding_ms": metrics.embedding_ms,
        "semantic_retrieval_ms": metrics.semantic_retrieval_ms,
        "bm25_ms": metrics.bm25_ms,
        "rrf_ms": metrics.rrf_ms,
        "rerank_ms": metrics.rerank_ms,
        "reranker_load_ms": metrics.reranker_load_ms,
        "retrieval_ms": metrics.total_retrieval_ms,
        "compression_ms": response.compression.get("execution_ms"),
        "generation_ms": metrics.generation_ms,
        "pipeline_ms": metrics.execution_ms,
    }


def evaluate_case(service, case, config: str, evidence_chunks, document_ids) -> dict:
    """Run one case; any exception becomes an `error` result instead of stopping the run."""
    result = {
        "config": config,
        "case_id": case.id,
        "category": case.category,
        "question": case.question,
        "expected_status": case.expected_status,
        "expected_facts": [f.model_dump() for f in case.expected_facts],
        "required_evidence": [e.model_dump() for e in case.required_evidence],
        "reviewed": case.reviewed,
        "status": None,
        "answer": None,
        "error": None,
    }
    start = perf_counter()
    try:
        response = service.ask(build_request(config, case.question, document_ids))
    except Exception as exc:  # noqa: BLE001 - one failing case must not stop the run.
        result["wall_ms"] = (perf_counter() - start) * 1000
        result["error"] = f"{type(exc).__name__}: {str(exc)[:500]}"
        # Unknown, not zero: retrieval/context metrics do not apply to a failed call.
        result["metrics"] = {
            "precision_at_k": None,
            "recall_at_k": None,
            "reciprocal_rank": None,
            "context_recall": None,
            "answer_correct": False,
            "citation_validity": None,
            "citation_support": None,
            "evidence_retrieved": [],
            "evidence_in_context": [],
        }
        result["failure_stage"] = "error"
        return result
    result["wall_ms"] = (perf_counter() - start) * 1000
    relevant = {chunk for chunks in evidence_chunks for chunk in chunks}
    final = response.retrieval_stages.get("final", [])
    retrieved_ids = [hit["chunk_id"] for hit in final]
    evidence = [(e.document_id, e.quote) for e in case.required_evidence]
    context = [(s.document_id, s.context_text) for s in response.sources]
    raw_answer = _raw_answer(response)
    cited = m.cited_ids(raw_answer)
    context_ids = [s.source_id for s in response.sources]
    sources_by_id = {s.source_id: (s.document_id, s.context_text) for s in response.sources}
    evidence_retrieved = [bool(set(retrieved_ids) & set(chunks)) for chunks in evidence_chunks]
    evidence_in_context = m.evidence_present(context, evidence)
    # Errors from the generator are visible states, not answers.
    error = response.error if response.status == "generation_failed" else None
    correct = m.answer_correct(
        case.expected_status,
        response.status,
        response.answer,
        [f.variants for f in case.expected_facts],
    )
    usage = response.query_optimization.get("usage") or {}
    result.update(
        status=response.status,
        answer=response.answer,
        raw_answer=raw_answer,
        validation_error=response.error if response.status == "invalid_generated_output" else None,
        error=error,
        cited_source_ids=cited,
        retrieved=[
            {
                "rank": hit["rank"],
                "chunk_id": hit["chunk_id"],
                "document_id": hit["payload"]["document_id"],
                "text": hit["payload"]["text"],
                "similarity": hit.get("similarity"),
                "bm25_score": hit.get("bm25_score"),
                "rrf_score": hit.get("rrf_score"),
                "reranker_score": hit.get("reranker_score"),
                "relevant": hit["chunk_id"] in relevant,
            }
            for hit in final
        ],
        context=[
            {
                "source_id": s.source_id,
                "chunk_id": s.chunk_id,
                "document_id": s.document_id,
                "context_text": s.context_text,
                "compressed": s.context_text != s.text,
            }
            for s in response.sources
        ],
        # ask() reports exclusion counts, not reasons; list which retrieved chunks were dropped.
        excluded_chunks=response.metrics.excluded_chunks,
        retrieved_not_in_context=[
            chunk for chunk in retrieved_ids if chunk not in {s.chunk_id for s in response.sources}
        ],
        optimization={
            "status": response.query_optimization.get("status"),
            "effective_queries": response.query_optimization.get("effective_queries"),
            "fallback_reasons": response.query_optimization.get("fallback_reasons"),
        },
        compression={
            "status": response.compression.get("status"),
            "removed_sentences": [
                s for c in response.compression.get("chunks", []) for s in c["removed_sentences"]
            ],
        },
        timings=_stage_timings(response),
        provider_tokens={
            "answer_input": response.metrics.input_tokens,
            "answer_output": response.metrics.output_tokens,
            "optimization_input": usage.get("input_tokens"),
            "optimization_output": usage.get("output_tokens"),
        },
        estimated_tokens={
            "method": response.token_budget.counting_method,
            "prompt_input": response.token_budget.estimated_input_tokens,
            "context": response.token_budget.estimated_context_tokens,
        },
        metrics={
            "precision_at_k": m.precision_at_k(retrieved_ids, relevant),
            "recall_at_k": m.recall_at_k(retrieved_ids, evidence_chunks),
            "reciprocal_rank": m.reciprocal_rank(retrieved_ids, relevant),
            "context_recall": m.context_recall(context, evidence),
            "answer_correct": correct,
            "citation_validity": m.citation_validity(cited, context_ids),
            "citation_support": m.citation_support(cited, sources_by_id, evidence),
            "evidence_retrieved": evidence_retrieved,
            "evidence_in_context": evidence_in_context,
        },
    )
    result["failure_stage"] = diagnose(
        correct=correct,
        expected_status=case.expected_status,
        actual_status=response.status,
        error=error,
        evidence_retrieved=evidence_retrieved,
        evidence_in_context=evidence_in_context,
    )
    return result


def _latency(values):
    return {
        "median": m.median(values),
        "p95": m.percentile(values, 95),
        "n": sum(v is not None for v in values),
    }


def _total(values):
    present = [v for v in values if v is not None]
    return {"total": sum(present) if present else None, "n": len(present)}


def aggregate(results: list[dict]) -> dict:
    """Per-configuration averages; every average reports how many cases it covers."""
    output = {}
    for config in dict.fromkeys(r["config"] for r in results):
        rows = [r for r in results if r["config"] == config]
        ok = [r for r in rows if r["failure_stage"] != "error"]
        metric = lambda key, rs=rows: [r["metrics"][key] for r in rs]  # noqa: E731
        unanswerable = [r for r in ok if r["expected_status"] == "insufficient_context"]
        answerable = [r for r in ok if r["expected_status"] == "answered"]
        stages = (
            "optimization_ms",
            "embedding_ms",
            "retrieval_ms",
            "rerank_ms",
            "compression_ms",
            "generation_ms",
            "pipeline_ms",
        )
        output[config] = {
            "cases": len(rows),
            "errors": len(rows) - len(ok),
            "answer_correctness": m.mean_coverage(metric("answer_correct")),
            "precision_at_k": m.mean_coverage(metric("precision_at_k")),
            "recall_at_k": m.mean_coverage(metric("recall_at_k")),
            "mrr": m.mean_coverage(metric("reciprocal_rank")),
            "context_recall": m.mean_coverage(metric("context_recall")),
            "correct_refusal_rate": {
                "mean": m.rate(
                    sum(r["status"] == "insufficient_context" for r in unanswerable),
                    len(unanswerable),
                ),
                "n": len(unanswerable),
            },
            "wrong_refusal_rate": {
                "mean": m.rate(
                    sum(r["status"] == "insufficient_context" for r in answerable), len(answerable)
                ),
                "n": len(answerable),
            },
            "citation_validity": m.mean_coverage(metric("citation_validity")),
            "citation_support": m.mean_coverage(metric("citation_support")),
            "latency_ms": _latency([r["wall_ms"] for r in ok]),
            "stage_latency_ms": {s: _latency([r["timings"][s] for r in ok]) for s in stages},
            "provider_tokens": {
                key: _total([r["provider_tokens"][key] for r in ok])
                for key in (
                    "answer_input",
                    "answer_output",
                    "optimization_input",
                    "optimization_output",
                )
            },
            "estimated_prompt_tokens": m.mean_coverage(
                [r["estimated_tokens"]["prompt_input"] for r in ok]
            ),
            "failures_by_stage": {s: sum(r["failure_stage"] == s for r in rows) for s in STAGES},
            "by_category": {
                category: {
                    "cases": len(group),
                    "correct": sum(r["metrics"]["answer_correct"] for r in group),
                }
                for category in dict.fromkeys(r["category"] for r in rows)
                for group in [[r for r in rows if r["category"] == category]]
            },
        }
    return output


def git_info(repository: Path) -> dict:
    def git(*args):
        try:
            return subprocess.run(
                ["git", *args],
                cwd=repository,
                capture_output=True,
                text=True,
                timeout=10,
                check=True,
            ).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return None

    status = git("status", "--porcelain")
    return {
        "commit": git("rev-parse", "HEAD"),
        "dirty": bool(status) if status is not None else None,
    }


def model_digests(settings, http) -> dict:
    """Digests reported by Ollama /api/tags; None if unavailable."""
    try:
        response = http.get(f"{str(settings.ollama_base_url).rstrip('/')}/api/tags", timeout=10)
        response.raise_for_status()
        tags = {item["name"]: item.get("digest") for item in response.json()["models"]}
    except Exception:  # noqa: BLE001 - provenance is best-effort, reported as None.
        tags = {}

    def digest(name):
        return tags.get(name) or tags.get(f"{name}:latest")

    return {
        "embedding": digest(settings.embedding_model),
        "generation": digest(settings.generation_model),
    }


def reranker_commit(settings) -> str | None:
    """Commit the local Hugging Face cache resolves the configured revision to."""
    base = Path(settings.reranker_cache_directory or Path.home() / ".cache/huggingface/hub")
    ref = (
        base
        / f"models--{settings.reranker_model.replace('/', '--')}"
        / "refs"
        / settings.reranker_revision
    )
    return ref.read_text().strip() if ref.is_file() else None


def measure_cold_start(settings, http) -> dict:
    """Unload both Ollama models, then time their first load. Reported separately."""
    base = str(settings.ollama_base_url).rstrip("/")
    output = {}
    for role, model in (
        ("embedding", settings.embedding_model),
        ("generation", settings.generation_model),
    ):
        record = {"model": model, "unload_requested": False}
        try:
            http.post(
                f"{base}/api/generate", json={"model": model, "keep_alive": 0}, timeout=60
            ).raise_for_status()
            record["unload_requested"] = True
            start = perf_counter()
            if role == "embedding":
                body = {
                    "model": model,
                    "input": ["warm-up"],
                    "options": {"num_gpu": settings.ollama_num_gpu},
                }
                data = http.post(
                    f"{base}/api/embed", json=body, timeout=settings.request_timeout_seconds
                ).json()
            else:
                body = {
                    "model": model,
                    "messages": [{"role": "user", "content": "Reply with OK."}],
                    "stream": False,
                    "options": {"num_predict": 4, "num_gpu": settings.ollama_num_gpu},
                }
                data = http.post(
                    f"{base}/api/chat", json=body, timeout=settings.generation_timeout_seconds
                ).json()
            record["first_call_wall_ms"] = (perf_counter() - start) * 1000
            load = data.get("load_duration")
            record["ollama_load_ms"] = load / 1e6 if isinstance(load, int) else None
        except Exception as exc:  # noqa: BLE001
            record["error"] = f"{type(exc).__name__}: {str(exc)[:200]}"
        output[role] = record
    output["reranker"] = {
        "model": settings.reranker_model,
        "note": "Load time is the reranker_load_ms of the first reranking warm-up in this process.",
        "load_ms": None,
    }
    return output


def ensure_corpus(service, corpus: dict[str, str], settings) -> dict:
    """Index (or reuse) the evaluation corpus in its dedicated collection only."""
    from ai_service.processing import ChunkOptions, extract_document

    collection = service.chunks.collection
    if not collection.startswith(COLLECTION_PREFIX):
        raise ValueError(f"Refusing to index into non-evaluation collection {collection!r}")
    indexing = []
    for document_id, text in corpus.items():
        document = extract_document(text.encode(), f"{document_id}.md", document_id, settings)
        result = service.chunks.index_file(
            document,
            ChunkOptions(**CHUNKING),
            {"department": document_id.split("-")[0], "category": "evaluation"},
        )
        indexing.append(
            {
                k: result.get(k)
                for k in ("document_id", "total_chunks", "reused_embeddings", "removed_chunks")
            }
        )
    payloads = service.chunks.lexical_payloads()
    stale = sorted({p["document_id"] for p in payloads} - set(corpus))
    for document_id in stale:  # Only inside the dedicated evaluation collection.
        service.chunks.delete(document_id)
    if stale:
        payloads = service.chunks.lexical_payloads()
    return {"indexing": indexing, "removed_stale_documents": stale, "payloads": payloads}


class BenchmarkRun:
    """Holds one run file and rewrites it atomically after every case."""

    def __init__(self, directory: Path, record: dict):
        self.directory = Path(directory)
        self.record = record
        self.path = run_path(self.directory, record["run_id"])

    def save(self):
        self.record["aggregates"] = aggregate(self.record["results"])
        write_json_atomic(self.path, self.record)

    def add(self, result: dict):
        self.record["results"].append(result)
        self.save()


def run_benchmark(
    service,
    dataset,
    *,
    corpus: dict[str, str],
    settings,
    runs_directory: Path,
    configs: list[str],
    case_ids: list[str] | None = None,
    http=None,
    repository: Path | None = None,
    warmup: bool = True,
    cold_start: bool = True,
    dataset_path: Path = DATASET_PATH,
    log=print,
) -> BenchmarkRun:
    unknown = [c for c in configs if c not in CONFIGURATIONS]
    if unknown:
        raise ValueError(f"Unknown configurations: {unknown}")
    cases = [c for c in dataset.cases if case_ids is None or c.id in case_ids]
    missing = sorted(set(case_ids or []) - {c.id for c in cases})
    if missing:
        raise ValueError(f"Unknown case IDs: {missing}")
    start = perf_counter()
    prepared = ensure_corpus(service, corpus, settings)
    evidence = resolve_evidence(dataset, prepared["payloads"])  # Fails loudly before any run.
    document_ids = sorted(corpus)
    counts = dataset.reviewed_counts()
    record = {
        "schema_version": SCHEMA_VERSION,
        "run_id": new_run_id(),
        "created_at": datetime.now(UTC).isoformat(),
        "completed_at": None,
        "status": "running",
        "git": git_info(repository) if repository else {"commit": None, "dirty": None},
        "dataset": {
            "path": Path(dataset_path).name,
            "version": dataset.version,
            "sha256": sha256_file(dataset_path),
            "case_count": len(dataset.cases),
            "selected_cases": [c.id for c in cases],
            **counts,
        },
        "corpus": {
            "sha256": corpus_sha256(CORPUS_DIRECTORY),
            "documents": len(corpus),
            "chunks": len(prepared["payloads"]),
            "collection": service.chunks.collection,
            "chunking": CHUNKING,
            "indexing": prepared["indexing"],
            "removed_stale_documents": prepared["removed_stale_documents"],
        },
        "models": {
            "embedding": {"name": settings.embedding_model},
            "generation": {"name": settings.generation_model},
            "reranker": {
                "name": settings.reranker_model,
                "revision": settings.reranker_revision,
                "resolved_commit": reranker_commit(settings),
            },
        },
        "prompt_versions": {
            "answer": PROMPT_VERSION,
            "query_optimization": OPTIMIZATION_PROMPT_VERSION,
        },
        "settings": {
            "shared_request": SHARED_REQUEST,
            "generation": {
                "temperature": settings.generation_temperature,
                "top_p": settings.generation_top_p,
                "max_output_tokens": settings.generation_max_output_tokens,
                "context_window": settings.generation_context_window,
                "timeout_seconds": settings.generation_timeout_seconds,
                "num_gpu": settings.ollama_num_gpu,
            },
            "retrieval": {
                "bm25_k1": settings.bm25_k1,
                "bm25_b": settings.bm25_b,
                "rrf_k": settings.rrf_k,
            },
            "optimization": {
                "max_output_tokens": settings.optimization_max_output_tokens,
                "concurrency": settings.optimization_concurrency,
            },
            "reranker": {
                "threads": settings.reranker_threads,
                "batch_size": settings.reranker_batch_size,
            },
        },
        "configurations": [
            {
                "name": name,
                "label": CONFIGURATIONS[name][0],
                "request": {**SHARED_REQUEST, **OFF, **CONFIGURATIONS[name][1]},
            }
            for name in configs
        ],
        "host": {"platform": platform.platform(), "python": platform.python_version()},
        "cold_start": None,
        "warmups": {},
        "results": [],
        "aggregates": {},
    }
    if http is not None:
        digests = model_digests(settings, http)
        record["models"]["embedding"]["digest"] = digests["embedding"]
        record["models"]["generation"]["digest"] = digests["generation"]
    run = BenchmarkRun(runs_directory, record)
    run.save()
    log(f"run {record['run_id']} -> {run.path}")
    try:
        if cold_start and http is not None:
            record["cold_start"] = measure_cold_start(settings, http)
            run.save()
        for config in configs:
            if warmup:
                warm_start = perf_counter()
                try:
                    response = service.ask(build_request(config, WARMUP_QUESTION, document_ids))
                    warm = {
                        "status": response.status,
                        "reranker_load_ms": response.metrics.reranker_load_ms,
                    }
                except Exception as exc:  # noqa: BLE001
                    warm = {"error": f"{type(exc).__name__}: {str(exc)[:200]}"}
                warm["wall_ms"] = (perf_counter() - warm_start) * 1000
                warm["excluded_from_aggregates"] = True
                record["warmups"][config] = warm
                if warm.get("reranker_load_ms") is not None and record["cold_start"]:
                    record["cold_start"]["reranker"]["load_ms"] = warm["reranker_load_ms"]
                run.save()
            for case in cases:
                result = evaluate_case(service, case, config, evidence[case.id], document_ids)
                run.add(result)
                log(
                    f"{config:20} {case.id:16} {result['status'] or 'error':24} "
                    f"{result['failure_stage'] or 'correct':10} {result['wall_ms']:9.1f} ms"
                )
    except KeyboardInterrupt:
        record["status"] = "interrupted"
        record["wall_ms"] = (perf_counter() - start) * 1000
        run.save()
        raise
    record["status"] = "completed"
    record["completed_at"] = datetime.now(UTC).isoformat()
    record["wall_ms"] = (perf_counter() - start) * 1000
    run.save()
    return run
