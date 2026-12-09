"""Opt-in native Qdrant + real Ollama verification, separate from mocked tests."""

import os
from uuid import uuid4

import pytest
from test_processing import SAMPLES

from ai_service.chunk_store import open_chunk_service
from ai_service.config import Settings
from ai_service.processing import ChunkOptions, extract_document
from ai_service.qdrant_schemas import PersistentSearchInput

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_QDRANT_INTEGRATION") != "1",
    reason="Requires real Ollama and native Qdrant; RUN_QDRANT_INTEGRATION=1",
)


def test_real_file_index_reuse_reconnect_update_search_delete():
    settings = Settings(qdrant_chunk_collection=f"hub_chunks_test_{uuid4().hex}")
    options = ChunkOptions(chunk_size=200, chunk_overlap=40)
    try:
        with open_chunk_service(settings) as service:
            count = 0
            for kind in ("pdf", "docx", "txt", "md"):
                path = SAMPLES / f"policies.{kind}"
                document = extract_document(path.read_bytes(), path.name, kind, settings)
                result = service.index_file(document, options, {"category": "policy"})
                count += result["total_chunks"]
                assert result["metrics"]["embedded_texts"] == result["total_chunks"]
                assert result["dimensions"] > 0
                assert (
                    service.index_file(document, options)["reused_embeddings"]
                    == result["total_chunks"]
                )
            assert service.list_documents()["document_count"] == 4
            assert service.list_documents()["chunk_count"] == count
            hits = service.search(
                PersistentSearchInput(query="How do I back up MariaDB?", top_k=3)
            )["results"]
            assert "MariaDB" in hits[0]["text"]
        with open_chunk_service(settings) as service:
            assert service.list_documents()["chunk_count"] == count
            previous = service.document_chunks("txt")["total_chunks"]
            updated = extract_document(
                b"New HR leave policy: twenty-five days.", "policies.txt", "txt", settings
            )
            result = service.index_file(updated, options)
            assert result["total_chunks"] == 1 and result["removed_chunks"] == previous
            assert service.delete("txt")["deleted_chunks"] == 1
            assert service.list_documents()["document_count"] == 3
    finally:
        # Remove only the uniquely named collection created by this test.
        with open_chunk_service(settings) as service:
            if service.client.collection_exists(settings.qdrant_chunk_collection):
                service.client.delete_collection(settings.qdrant_chunk_collection)
