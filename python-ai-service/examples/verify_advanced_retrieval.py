#!/usr/bin/env python3
"""Explicit live experiment in a separate collection; leaves reproducible evidence."""

import json
import platform
import resource
from pathlib import Path
from time import perf_counter

from ai_service.config import Settings
from ai_service.processing import ChunkOptions, extract_document
from ai_service.rag_schemas import RagRequest
from ai_service.rag_service import open_rag_service

OUTPUT = Path(__file__).resolve().parents[2] / "docs/verification/phase_4_7_1.json"
COLLECTION = "phase_4_7_1_verification"
FIXTURES = {
    "hr": (
        "HR",
        "Fictional Cedar HR policy. Employees receive 24 paid vacation days per year. "
        "Submit annual leave requests to HR ten working days before departure.",
    ),
    "quality": (
        "Database",
        "Fictional Cedar policy NDMO-DQ-007. Database administrators must validate "
        "employee_records for duplicate employee_id values every Monday. Record the "
        "duplicate count in quality_audit_log.",
    ),
    "backup": (
        "Database",
        "Fictional Cedar database policy. MariaDB backups run at 02:00 every night. "
        "Encrypt backups and test restoration monthly. SQL statements may leave locks "
        "open until a transaction commits.",
    ),
    "leave": (
        "Database",
        "Fictional Cedar database maintenance. Before you leave the database console, "
        "close the session. Never leave a SQL transaction open. The employee_records "
        "table stores employee profiles.",
    ),
    "it": (
        "IT",
        "Fictional Cedar IT help desk. Reset passwords using the support portal. A "
        "locked account requires identity verification by the IT technician.",
    ),
}


def snapshot(client):
    """Hash existing data, excluding our explicitly isolated experiment collection."""
    import hashlib

    output = {}
    for collection in client.get_collections().collections:
        if collection.name == COLLECTION:
            continue
        rows, offset = [], None
        while True:
            batch, offset = client.scroll(
                collection.name, offset=offset, limit=256, with_payload=True, with_vectors=True
            )
            rows.extend(r.model_dump(mode="json") for r in batch)
            if offset is None:
                break
        rows.sort(key=lambda r: str(r["id"]))
        output[collection.name] = {
            "points": len(rows),
            "sha256": hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest(),
        }
    return output


def main():
    settings = Settings(qdrant_chunk_collection=COLLECTION, reranker_local_files_only=True)
    evidence = {
        "collection": COLLECTION,
        "platform": platform.platform(),
        "cpu": platform.processor(),
        "settings": {
            "embedding_model": settings.embedding_model,
            "reranker": settings.reranker_model,
            "revision": settings.reranker_revision,
            "threads": settings.reranker_threads,
            "device": "cpu",
            "candidate_top_k": 20,
            "final_top_k": 2,
            "min_similarity": -1,
        },
        "indexing": [],
        "runs": [],
    }
    start = perf_counter()
    with open_rag_service(settings) as service:
        evidence["before"] = snapshot(service.chunks.client)
        for key, (department, text) in FIXTURES.items():
            document = extract_document(text.encode(), f"{key}.txt", f"phase471-{key}", settings)
            result = service.chunks.index_file(
                document,
                ChunkOptions(chunk_size=1000, chunk_overlap=0),
                {"department": department, "category": "fictional-verification"},
            )
            evidence["indexing"].append(result)
        scope = [f"phase471-{key}" for key in FIXTURES]
        for question in [
            "NDMO-DQ-007 employee_records",
            "yearly holiday entitlement",
            "How many paid vacation days can employees take?",
            "leave",
        ]:
            for strategy, rerank in [
                ("semantic", False),
                ("bm25", False),
                ("hybrid", False),
                ("hybrid", True),
            ]:
                request = RagRequest(
                    question=question,
                    document_ids=scope,
                    retrieval_strategy=strategy,
                    reranking_enabled=rerank,
                    candidate_top_k=20,
                    final_top_k=2,
                    min_similarity=-1,
                )
                preview = service.preview(request)
                run = {
                    "question": question,
                    "strategy": strategy,
                    "reranking": rerank,
                    "preview": preview.model_dump(mode="json"),
                }
                # Run the existing answer/citation pipeline for each strategy on one question.
                if question == "How many paid vacation days can employees take?":
                    run["answer"] = service.ask(request).model_dump(mode="json")
                evidence["runs"].append(run)
                OUTPUT.write_text(json.dumps(evidence, indent=2))
                print(
                    question,
                    strategy,
                    rerank,
                    [(s.filename, s.similarity) for s in preview.sources],
                    preview.metrics.total_retrieval_ms,
                    flush=True,
                )
        evidence["after"] = snapshot(service.chunks.client)
        evidence["existing_data_unchanged"] = evidence["before"] == evidence["after"]
        evidence["fixture_document_count"] = len(scope)
        evidence["fixture_chunk_count"] = service.chunks.client.count(COLLECTION, exact=True).count
        evidence["collection_dimensions"] = service.chunks.client.get_collection(
            COLLECTION
        ).config.params.vectors.size
    evidence["wall_ms"] = (perf_counter() - start) * 1000
    evidence["peak_python_rss_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    OUTPUT.write_text(json.dumps(evidence, indent=2))
    print(OUTPUT, flush=True)


if __name__ == "__main__":
    main()
