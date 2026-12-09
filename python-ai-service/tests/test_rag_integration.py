"""Opt-in native CPU verification; creates/deletes only its unique test collection."""

import os
from pathlib import Path
from uuid import uuid4

import pytest

from ai_service.config import Settings
from ai_service.processing import ChunkOptions, extract_document
from ai_service.rag_schemas import RagRequest
from ai_service.rag_service import open_rag_service

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_RAG_INTEGRATION") != "1",
    reason="Requires native Qdrant and both Ollama models; RUN_RAG_INTEGRATION=1",
)


def test_native_cpu_rag_and_preview():
    settings = Settings(qdrant_chunk_collection=f"hub_rag_test_{uuid4().hex}")
    path = Path(__file__).resolve().parents[1] / "examples/samples/policies.pdf"
    try:
        with open_rag_service(settings) as service:
            document = extract_document(path.read_bytes(), path.name, "policies", settings)
            indexed = service.chunks.index_file(document, ChunkOptions(), {"department": "HR"})
            assert indexed["dimensions"] == 768
            preview = service.preview(RagRequest(question="How many vacation days?"))
            assert preview.sources and preview.metrics.generation is None
            result = service.ask(RagRequest(question="How many vacation days?"))
            assert result.status == "answered", result.model_dump()
            assert "20" in result.answer or "twenty" in result.answer.lower()
            assert result.cited_source_ids and result.metrics.input_tokens > 0
            assert result.metrics.output_tokens > 0 and result.metrics.generation_ms > 0
            assert result.metrics.retrieval["embedded_texts"] == 1
            assert result.token_budget.estimated_total_tokens <= settings.generation_context_window
            missing = service.ask(RagRequest(question="What actor died today?"))
            assert missing.status == "insufficient_context"
            assert missing.metrics.generation is None
            reused = service.chunks.index_file(document, ChunkOptions())
            assert reused["reused_embeddings"] == indexed["total_chunks"]
    finally:
        with open_rag_service(settings) as service:
            if service.chunks.client.collection_exists(settings.qdrant_chunk_collection):
                service.chunks.client.delete_collection(settings.qdrant_chunk_collection)
