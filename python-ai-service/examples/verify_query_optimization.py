#!/usr/bin/env python3
"""Manual native-model experiment; isolated collection, no quality judge or benchmark."""

import json
from pathlib import Path
from time import perf_counter

import verify_advanced_retrieval as previous
from optimization_cli import MODES

from ai_service.config import Settings
from ai_service.processing import ChunkOptions, extract_document
from ai_service.rag_schemas import RagRequest
from ai_service.rag_service import open_rag_service

COLLECTION = "phase_4_7_2_verification"
OUTPUT = Path(__file__).resolve().parents[2] / "docs/verification/phase_4_7_2.json"
QUESTIONS = [
    ("synonyms", "yearly holiday entitlement"),
    ("ambiguous", "leave"),
    ("identifier", "What does NDMO-DQ-007 require?"),
    ("table", "How are employee_records checked for duplicates?"),
    ("multi-part", "How many vacation days are available and how are leave requests submitted?"),
    ("unrelated", "How do coral reefs reproduce?"),
    ("unanswered", "What parental leave benefits are available?"),
]


def main():
    previous.COLLECTION = COLLECTION  # Exclude only this experiment from preservation hashes.
    settings = Settings(qdrant_chunk_collection=COLLECTION, reranker_local_files_only=True)
    evidence = {
        "collection": COLLECTION,
        "models": [settings.embedding_model, settings.generation_model],
        "runs": [],
        "indexing": [],
    }
    start = perf_counter()
    with open_rag_service(settings) as service:
        evidence["before"] = previous.snapshot(service.chunks.client)
        fixtures = {
            **previous.FIXTURES,
            "overview": (
                "HR",
                "Annual leave supports employee wellbeing. "
                "Vacation requests reach the people team through the staff portal. "
                "Managers review holiday requests during weekly planning. "
                "The office garden attracts butterflies during spring. "
                "The cafeteria serves seasonal fruit. The library offers travel books.",
            ),
        }
        scope = []
        for key, (department, text) in fixtures.items():
            identifier = f"phase472-{key}"
            scope.append(identifier)
            doc = extract_document(text.encode(), f"{key}.txt", identifier, settings)
            evidence["indexing"].append(
                service.chunks.index_file(
                    doc,
                    ChunkOptions(chunk_size=1200, chunk_overlap=0),
                    {"department": department, "category": "fictional-verification"},
                )
            )
        for kind, question in QUESTIONS:
            for mode, options in MODES.items():
                request = RagRequest(
                    question=question,
                    document_ids=scope,
                    retrieval_strategy="hybrid",
                    candidate_top_k=20,
                    final_top_k=3,
                    min_similarity=-1,
                    reranking_enabled=False,
                    query_rewriting_enabled=False,
                    multi_query_enabled=False,
                    context_compression_enabled=False,
                )
                request = request.model_copy(update=options)
                result = service.ask(request)
                evidence["runs"].append(
                    {
                        "kind": kind,
                        "mode": mode,
                        "request": request.model_dump(mode="json"),
                        "response": result.model_dump(mode="json"),
                    }
                )
                OUTPUT.parent.mkdir(parents=True, exist_ok=True)
                OUTPUT.write_text(json.dumps(evidence, indent=2))
                print(
                    kind,
                    mode,
                    result.status,
                    result.metrics.execution_ms,
                    result.query_optimization["status"],
                    result.compression["status"],
                    flush=True,
                )
        # Deliberately aggressive extraction demonstrates loss of requested facts.
        evidence["compression_tradeoff"] = []
        for enabled in (False, True):
            request = RagRequest(
                question=(
                    "How are vacation requests submitted "
                    "and what do the cafeteria and library offer?"
                ),
                document_ids=["phase472-overview"],
                retrieval_strategy="hybrid",
                candidate_top_k=20,
                final_top_k=1,
                min_similarity=-1,
                reranking_enabled=False,
                query_rewriting_enabled=False,
                multi_query_enabled=False,
                context_compression_enabled=enabled,
                compression_min_similarity=-1,
                compression_target_ratio=0.2,
                compression_min_sentences=1,
            )
            result = service.ask(request)
            evidence["compression_tradeoff"].append(
                {
                    "request": request.model_dump(mode="json"),
                    "response": result.model_dump(mode="json"),
                }
            )
        evidence["after"] = previous.snapshot(service.chunks.client)
        evidence["existing_data_unchanged"] = evidence["before"] == evidence["after"]
        evidence["document_count"] = len(scope)
        evidence["chunk_count"] = service.chunks.client.count(COLLECTION, exact=True).count
        evidence["dimensions"] = service.chunks.client.get_collection(
            COLLECTION
        ).config.params.vectors.size
    evidence["wall_ms"] = (perf_counter() - start) * 1000
    OUTPUT.write_text(json.dumps(evidence, indent=2))
    print(OUTPUT, flush=True)


if __name__ == "__main__":
    main()
