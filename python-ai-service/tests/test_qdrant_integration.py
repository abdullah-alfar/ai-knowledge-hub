"""Opt-in REAL Ollama + Qdrant tests. No mock embeddings or local-mode Qdrant."""

import os
from uuid import uuid4

import httpx
import pytest

from ai_service.config import Settings
from ai_service.provider import OllamaEmbeddingProvider
from ai_service.qdrant_runtime import make_qdrant_client
from ai_service.qdrant_schemas import PersistentDocument, PersistentSearchInput
from ai_service.qdrant_store import QdrantDocumentService, VectorStoreError

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_QDRANT_INTEGRATION") != "1",
    reason="Set RUN_QDRANT_INTEGRATION=1 with real Ollama and Qdrant running",
)


def test_real_index_search_filter_update_delete_and_reconnect():
    # Only this uniquely named test collection is removed by the test's cleanup.
    settings = Settings(qdrant_collection=f"hub_integration_{uuid4().hex}")
    client = make_qdrant_client(settings)
    documents = [
        PersistentDocument(
            id="it",
            text="Reset your password in the identity portal.",
            metadata={"department": "IT", "category": "support"},
        ),
        PersistentDocument(
            id="hr",
            text="Employees receive twenty days of paid annual leave.",
            metadata={"department": "HR", "category": "policy"},
        ),
        PersistentDocument(
            id="db",
            text="Back up MariaDB daily using mariadb-dump.",
            metadata={"department": "Database", "category": "administration"},
        ),
    ]
    try:
        with httpx.Client() as http_client:
            service = QdrantDocumentService(OllamaEmbeddingProvider(settings, http_client), client)
            assert service.index(documents)["metrics"]["embedded_texts"] == 3
            assert service.index(documents)["metrics"]["embedded_texts"] == 0
            result = service.search(
                PersistentSearchInput(query="How do I reset my password?", top_k=1)
            )
            assert result["results"][0]["id"] == "it"
            filtered = service.search(
                PersistentSearchInput(
                    query="How many days of leave?",
                    filters={"department": "HR", "category": "policy"},
                )
            )
            assert [hit["id"] for hit in filtered["results"]] == ["hr"]
            original_hash = service.get("it")["document"]["content_hash"]
            updated = PersistentDocument(
                id="it",
                text="Contact IT support to reset your password.",
                metadata={"department": "IT"},
            )
            assert service.index([updated], require_existing=True)["metrics"]["embedded_texts"] == 1
            assert service.get("it")["document"]["content_hash"] != original_hash
            service.delete("db")
            with pytest.raises(VectorStoreError) as exc:
                service.get("db")
            assert exc.value.status_code == 404
        # Fresh HTTP clients and service: no Python in-memory vectors survive this boundary.
        client.close()
        client = make_qdrant_client(settings)
        with httpx.Client() as http_client:
            service = QdrantDocumentService(OllamaEmbeddingProvider(settings, http_client), client)
            assert service.collection_info()["count"] == 2
            assert service.index([updated, documents[1]])["reused_embeddings"] == 2
            assert (
                service.search(PersistentSearchInput(query="Annual leave allowance", top_k=1))[
                    "results"
                ][0]["id"]
                == "hr"
            )
    finally:
        if client.collection_exists(settings.qdrant_collection):
            client.delete_collection(settings.qdrant_collection)
        client.close()
