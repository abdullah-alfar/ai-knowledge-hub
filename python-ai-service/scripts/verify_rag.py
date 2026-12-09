#!/usr/bin/env python3
"""Read-only native RAG verification against the currently indexed policies.

Run from the repository root:
uv run --project python-ai-service python python-ai-service/scripts/verify_rag.py
This does not index, update or delete any document. Output is actual model data.
Preview and ask are separate measured operations (one query embedding each).
"""

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx

from ai_service.rag_schemas import RagRequest
from ai_service.rag_service import open_rag_service

QUESTIONS = [
    "How many vacation days do employees receive?",
    "How do I reset my password?",
    "How often should MariaDB be backed up?",
    "What is the name of the actor who died today?",
    "How many sick leave days do employees receive?",
]


def snapshot(client):
    result = {}
    for collection in client.get_collections().collections:
        points, offset = [], None
        while True:
            page, offset = client.scroll(
                collection.name, limit=100, offset=offset, with_payload=True, with_vectors=True
            )
            points.extend(p.model_dump(mode="json") for p in page)
            if offset is None:
                break
        points.sort(key=lambda p: str(p["id"]))
        raw = json.dumps(points, sort_keys=True, ensure_ascii=False).encode()
        result[collection.name] = {
            "points": len(points),
            "sha256_payloads_vectors": hashlib.sha256(raw).hexdigest(),
        }
    return result


def main():
    output = {"executed_at_utc": datetime.now(UTC).isoformat(), "questions": []}
    destination = Path(__file__).resolve().parents[2] / "docs/phase-4.5-verification.json"
    with open_rag_service() as service:
        settings = service.settings
        output["configuration"] = {
            "embedding_model": settings.embedding_model,
            "generation_model": settings.generation_model,
            "num_gpu": settings.ollama_num_gpu,
            "top_k": settings.rag_top_k,
            "min_similarity": settings.rag_min_similarity,
            "max_context_tokens": settings.rag_max_context_tokens,
            "temperature": settings.generation_temperature,
            "top_p": settings.generation_top_p,
            "max_output_tokens": settings.generation_max_output_tokens,
            "context_window": settings.generation_context_window,
            "chunk_collection": settings.qdrant_chunk_collection,
        }
        output["collections_before"] = snapshot(service.chunks.client)
        output["indexed_documents"] = service.chunks.list_documents()
        output["collection_info"] = service.chunks.collection_info()
        base = str(settings.ollama_base_url).rstrip("/")
        output["ollama_version"] = httpx.get(f"{base}/api/version").json()
        for question in QUESTIONS:
            request = RagRequest(question=question)
            preview = service.preview(request)
            answer = service.ask(request)
            output["questions"].append(
                {
                    "question": question,
                    "preview": preview.model_dump(),
                    "response": answer.model_dump(),
                }
            )
            destination.write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n")
            print(
                json.dumps(
                    {
                        "question": question,
                        "status": answer.status,
                        "answer": answer.answer,
                        "metrics": answer.metrics.model_dump(),
                    },
                    ensure_ascii=False,
                ),
                flush=True,
            )
        output["collections_after"] = snapshot(service.chunks.client)
        output["collections_unchanged"] = (
            output["collections_before"] == output["collections_after"]
        )
    destination.write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n")
    print(f"Evidence saved to {destination}")


if __name__ == "__main__":
    main()
