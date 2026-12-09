"""Record real Phase 4.4 evidence. Requires native Qdrant and Ollama; no mocks."""

import json
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

from ai_service.chunk_store import open_chunk_service
from ai_service.config import Settings
from ai_service.main import create_app
from ai_service.processing import ChunkOptions, chunk_document, extract_document
from ai_service.provider import ProviderError
from ai_service.qdrant_schemas import PersistentSearchInput


def snapshot(client, collection):
    if not client.collection_exists(collection):
        return {"exists": False}
    records, offset = [], None
    while True:
        batch, offset = client.scroll(
            collection, limit=256, offset=offset, with_vectors=True, with_payload=True
        )
        records.extend(record.model_dump() for record in batch)
        if offset is None:
            break
    raw = json.dumps(records, sort_keys=True).encode()
    return {"exists": True, "count": len(records), "sha256": sha256(raw).hexdigest()}


def main():
    settings = Settings()
    options = ChunkOptions(chunk_size=200, chunk_overlap=40)
    root = Path(__file__).resolve().parents[2]
    evidence = {
        "executed_at_utc": datetime.now(UTC).isoformat(),
        "cpu_num_gpu": settings.ollama_num_gpu,
        "options": options.model_dump(),
        "index": {},
        "reuse": {},
        "previews": {},
        "searches": {},
    }
    samples = Path(__file__).parent / "samples"
    with open_chunk_service(settings) as service:
        evidence["phase43_before"] = snapshot(service.client, settings.qdrant_collection)
        evidence["qdrant"] = httpx.get(str(settings.qdrant_url)).json()
        evidence["models"] = httpx.get(
            f"{str(settings.ollama_base_url).rstrip('/')}/api/tags"
        ).json()
        for suffix in ("pdf", "docx", "txt", "md"):
            path = samples / f"policies.{suffix}"
            doc = extract_document(path.read_bytes(), path.name, f"phase44-{suffix}", settings)
            evidence["previews"][suffix] = {
                "document": doc.model_dump(),
                "chunks": [c.model_dump() for c in chunk_document(doc, options)],
            }
            evidence["index"][suffix] = service.index_file(
                doc, options, {"department": "Training", "category": "policy"}
            )
            evidence["reuse"][suffix] = service.index_file(
                doc, options, {"department": "Training", "category": "policy"}
            )
        evidence["listing"] = service.list_documents()
        evidence["collection"] = service.collection_info()
        for label, query in {
            "hr": "How many paid vacation days do employees receive?",
            "it": "How can I reset a forgotten password?",
            "database": "How should I back up MariaDB and verify recovery?",
        }.items():
            evidence["searches"][label] = service.search(
                PersistentSearchInput(query=query, top_k=3, exact=True)
            )
        evidence["filtered_search"] = service.search(
            PersistentSearchInput(
                query="password reset",
                filters={"department": "Training", "category": "policy"},
                top_k=1,
            )
        )
        scratch = f"verification-{uuid4().hex}"
        old = extract_document(b"Old policy. " * 40, "update.txt", scratch, settings)
        evidence["update_initial"] = service.index_file(old, options)
        new = extract_document(b"Updated IT password policy.", "update.txt", scratch, settings)
        evidence["update"] = service.index_file(new, options)
        # Highly token-dense, but within the 30,000-character chunk limit. Ollama must
        # reject excessive context rather than truncate it; keep existing chunks intact.
        oversized = extract_document(("x " * 14999).encode(), "update.txt", scratch, settings)
        try:
            evidence["context_limit"] = {
                "result": service.index_file(
                    oversized, ChunkOptions(chunk_size=30000, chunk_overlap=0)
                )
            }
        except ProviderError as exc:
            evidence["context_limit"] = {
                "status": exc.status_code,
                "error": str(exc),
                "existing_text": service.document_chunks(scratch)["chunks"][0]["text"],
            }
        evidence["delete"] = service.delete(scratch)
        evidence["phase43_after"] = snapshot(service.client, settings.qdrant_collection)
        assert evidence["phase43_before"] == evidence["phase43_after"]
    # A fresh service/client has no cached document embeddings or compatibility probe.
    with open_chunk_service(settings) as service:
        evidence["fresh_service"] = service.list_documents()
        path = samples / "policies.txt"
        doc = extract_document(path.read_bytes(), path.name, "phase44-txt", settings)
        evidence["fresh_service_reuse"] = service.index_file(
            doc, options, {"department": "Training", "category": "policy"}
        )
    # Real model and native Qdrant behind the API, with no fake transport.
    with TestClient(create_app(settings)) as api:
        evidence["api"] = {}
        for endpoint in ("preview/text", "preview/chunks"):
            response = api.post(
                f"/api/v1/chunks/{endpoint}",
                files={"file": ("../policies.pdf", (samples / "policies.pdf").read_bytes())},
                data={"document_id": "preview", "chunk_size": 200, "chunk_overlap": 40},
            )
            assert response.status_code == 200, response.text
            evidence["api"][endpoint] = response.json()
        response = api.post(
            "/api/v1/chunks/search", json={"query": "How do I reset my password?", "top_k": 1}
        )
        assert response.status_code == 200, response.text
        evidence["api"]["search"] = response.json()
    output = root / "docs/phase-4.4-verification.json"
    output.write_text(json.dumps(evidence, indent=2) + "\n")
    print(f"Saved actual execution evidence: {output}")
    print(
        json.dumps(
            {
                "documents": evidence["listing"]["document_count"],
                "chunks": evidence["listing"]["chunk_count"],
                "dimensions": evidence["collection"]["dimensions"],
                "phase43_unchanged": evidence["phase43_before"] == evidence["phase43_after"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
