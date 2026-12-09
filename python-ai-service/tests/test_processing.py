"""Extraction uses real parsers; indexing tests mock only Ollama inference."""

import json
from contextlib import closing
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from pypdf import PdfWriter
from qdrant_client import QdrantClient

from ai_service.chunk_store import QdrantChunkService
from ai_service.config import Settings
from ai_service.main import create_app
from ai_service.processing import (
    ChunkOptions,
    ProcessingError,
    chunk_document,
    extract_document,
)
from ai_service.provider import OllamaEmbeddingProvider, ProviderError
from ai_service.qdrant_schemas import PersistentSearchInput
from ai_service.qdrant_store import VectorStoreError

SAMPLES = Path(__file__).resolve().parents[1] / "examples/samples"


def extracted(
    text="One paragraph. Two sentences.\n\nAnother paragraph.", name="policies.txt", settings=None
):
    return extract_document(text.encode(), name, "doc", settings or Settings(_env_file=None))


@pytest.mark.parametrize("suffix", ["pdf", "docx", "txt", "md", "markdown"])
def test_supported_formats(suffix):
    path = SAMPLES / f"policies.{suffix if suffix != 'markdown' else 'md'}"
    result = extract_document(path.read_bytes(), f"../policies.{suffix}", "sample", Settings())
    text = "\n".join(page.text for page in result.pages)
    assert "MariaDB" in text and "password" in text and "vacation" in text
    assert result.filename == f"policies.{suffix}"
    assert result.document_id == "sample"
    assert result.pages[0].page_number == (1 if suffix == "pdf" else None)
    if suffix == "docx":
        assert "Owner: Training Team" in text


@pytest.mark.parametrize(
    "data,name,message",
    [
        (b"text", "a.csv", "Supported"),
        (b"", "a.txt", "empty"),
        (b" \n", "a.txt", "no extractable"),
        (b"bad", "a.pdf", "corrupted"),
        (b"bad", "a.docx", "corrupted"),
        (b"\xff", "a.txt", "corrupted"),
        (b"\x00", "a.txt", "binary"),
    ],
)
def test_extraction_errors(data, name, message):
    with pytest.raises(ProcessingError, match=message):
        extract_document(data, name, "id", Settings())


def test_blank_or_scanned_pdf_explicit_error():
    stream = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    writer.write(stream)
    with pytest.raises(ProcessingError, match="scanned or blank.*OCR"):
        extract_document(stream.getvalue(), "scan.pdf", "id", Settings())


def test_limits_and_safe_filename():
    assert extracted(name=r"C:\private\policies.txt").filename == "policies.txt"
    for settings in [Settings(max_upload_bytes=1), Settings(max_extracted_characters=1)]:
        with pytest.raises(ProcessingError) as error:
            extracted(settings=settings)
        assert error.value.status_code == 413
    with pytest.raises(ProcessingError):
        extract_document(b"a", "a.txt", " ", Settings())


@pytest.mark.parametrize(
    "options",
    [
        {"chunk_size": 0},
        {"chunk_overlap": -1},
        {"chunk_size": 100, "chunk_overlap": 100},
        {"chunk_size": True},
        {"chunk_size": 30001},
        {"chunking_strategy": "semantic"},
    ],
)
def test_invalid_chunk_options(options):
    with pytest.raises(ValidationError):
        ChunkOptions(**options)


@pytest.mark.parametrize(
    "settings",
    [
        {"chunk_size": 100},
        {"chunking_strategy": "invalid"},
        {"qdrant_chunk_collection": "ai_knowledge_hub"},
    ],
)
def test_invalid_settings(settings):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **settings)


@pytest.mark.parametrize("strategy", ["fixed", "recursive", "paragraph"])
def test_boundaries_overlap_and_no_text_loss(strategy):
    doc = extracted()
    chunks = chunk_document(
        doc, ChunkOptions(chunk_size=20, chunk_overlap=3, chunking_strategy=strategy)
    )
    assert all(len(c.text) <= 20 for c in chunks)
    for previous, current in zip(chunks, chunks[1:], strict=False):
        assert previous.end_char - current.start_char == 3
        assert previous.text[-3:] == current.text[:3]
    restored = chunks[0].text + "".join(c.text[3:] for c in chunks[1:])
    assert restored == doc.pages[0].text


def test_preferred_boundaries_and_oversized_paragraph():
    doc = extracted("First sentence. Second.\n\nAnother paragraph goes here.")
    recursive = chunk_document(doc, ChunkOptions(chunk_size=20, chunk_overlap=0))
    assert recursive[0].text == "First sentence. "
    paragraph = chunk_document(
        doc, ChunkOptions(chunk_size=30, chunk_overlap=0, chunking_strategy="paragraph")
    )
    assert paragraph[0].text.endswith("\n\n")
    huge = chunk_document(
        extracted("x" * 70),
        ChunkOptions(chunk_size=20, chunk_overlap=0, chunking_strategy="paragraph"),
    )
    assert [len(c.text) for c in huge] == [20, 20, 20, 10]
    with pytest.raises(ProcessingError, match="MAX_DOCUMENT_CHUNKS"):
        chunk_document(doc, ChunkOptions(chunk_size=2, chunk_overlap=0), max_chunks=1)


def test_pdf_chunks_never_cross_pages():
    doc = extract_document((SAMPLES / "policies.pdf").read_bytes(), "p.pdf", "p", Settings())
    chunks = chunk_document(doc, ChunkOptions())
    assert {c.page_number for c in chunks} == {1, 2, 3, 4}
    assert all(
        c.text == doc.pages[c.page_number - 1].text[c.start_char : c.end_char] for c in chunks
    )


@pytest.fixture
def harness():
    calls = []
    state = {"fail": False}

    def handler(request):
        body = json.loads(request.content)
        calls.append(body)
        if state["fail"]:
            return httpx.Response(400)
        vectors = [[0.0, 1.0] if "MariaDB" in text else [1.0, 0.0] for text in body["input"]]
        return httpx.Response(
            200,
            json={
                "model": "nomic-embed-text",
                "embeddings": vectors,
                "prompt_eval_count": len(vectors) * 2,
            },
        )

    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport) as http, closing(QdrantClient(":memory:")) as client:
        provider = OllamaEmbeddingProvider(Settings(_env_file=None), http)
        yield QdrantChunkService(provider, client), calls, state, transport


def test_index_reuse_update_obsolete_and_delete(harness):
    service, calls, *_ = harness
    options = ChunkOptions(chunk_size=20, chunk_overlap=0, chunking_strategy="fixed")
    doc = extracted("A" * 20 + "B" * 20 + "C" * 20)
    first = service.index_file(doc, options, {"department": "HR"})
    assert first["total_chunks"] == 3 and first["metrics"]["embedded_texts"] == 3
    assert calls[-1]["truncate"] is False
    assert all(text.startswith("search_document: ") for text in calls[-1]["input"])
    assert service.index_file(doc, options)["reused_embeddings"] == 3
    assert len(calls) == 2  # probe + initial batch only
    before = service.document_chunks("doc")["chunks"]
    assert before[0]["metadata"] == {}  # Metadata-only updates reuse vectors.
    update = service.index_file(extracted("A" * 20 + "D" * 10), options)
    assert update["reused_embeddings"] == 1 and update["removed_chunks"] == 2
    assert update["metrics"]["embedded_texts"] == 1
    after = service.document_chunks("doc")["chunks"]
    assert before[0]["chunk_id"] == after[0]["chunk_id"]
    assert all(p["total_chunks"] == 2 for p in after)
    assert service.list_documents()["chunk_count"] == 2
    assert service.delete("doc")["deleted_chunks"] == 2
    assert service.list_documents()["document_count"] == 0
    with pytest.raises(VectorStoreError, match="not found"):
        service.document_chunks("doc")


def test_duplicate_chunk_ids_and_reuse_after_movement(harness):
    service, *_ = harness
    options = ChunkOptions(chunk_size=5, chunk_overlap=0, chunking_strategy="fixed")
    service.index_file(extracted("aaaaabbbbbaaaaa"), options)
    before = service.document_chunks("doc")["chunks"]
    assert len({p["chunk_id"] for p in before}) == 3
    result = service.index_file(extracted("bbbbbaaaaaaaaaa"), options)
    assert result["reused_embeddings"] == 3
    assert result["metrics"]["embedded_texts"] == 0
    assert service.document_chunks("doc")["chunks"][0]["chunk_id"] == before[1]["chunk_id"]


def test_failed_embeddings_leave_existing_chunks(harness):
    service, _, state, _ = harness
    service.index_file(extracted("old policy"), ChunkOptions())
    state["fail"] = True
    with pytest.raises(ProviderError):
        service.index_file(extracted("new policy"), ChunkOptions())
    assert service.document_chunks("doc")["chunks"][0]["text"] == "old policy"


def test_batches_above_64_and_usage(harness):
    service, calls, *_ = harness
    result = service.index_file(extracted("a" * 130), ChunkOptions(chunk_size=1, chunk_overlap=0))
    assert [len(c["input"]) for c in calls] == [1, 64, 64, 2]
    assert result["metrics"]["embedded_texts"] == 130
    assert [b["ollama_prompt_eval_count"] for b in result["metrics"]["embedding_batches"]] == [
        128,
        128,
        4,
    ]


def test_search_filter_ranking_and_phase43_isolation(harness):
    service, calls, *_ = harness
    service.index_file(extracted("HR vacation"), ChunkOptions(), {"department": "HR"})
    database = extracted("MariaDB backup")
    database.document_id = "database"
    service.index_file(database, ChunkOptions(), {"department": "Database"})
    result = service.search(PersistentSearchInput(query="MariaDB", top_k=1, min_similarity=0.9))
    assert result["results"][0]["payload"]["document_id"] == "database"
    assert result["results"][0]["rank"] == 1
    assert calls[-1]["input"][0].startswith("search_query: ")
    result = service.search(PersistentSearchInput(query="MariaDB", filters={"department": "HR"}))
    assert [h["payload"]["document_id"] for h in result["results"]] == ["doc"]
    assert not service.client.collection_exists(service.settings.qdrant_collection)


def test_api_previews_no_model_and_upload_crud(harness):
    service, calls, _, transport = harness
    with TestClient(create_app(service.settings, transport, service.client)) as api:

        def upload(path, content=b"HR vacation", **data):
            return api.post(
                "/api/v1/chunks/" + path,
                files={"file": ("../p.txt", content)},
                data={"document_id": "api-doc", **data},
            )

        assert upload("preview/text").json()["filename"] == "p.txt"
        assert upload("preview/chunks").json()["chunks"][0]["text"] == "HR vacation"
        assert calls == []
        assert upload("preview/chunks", chunk_size="10", chunk_overlap="10").status_code == 422
        assert upload("documents", metadata="[]").status_code == 422
        assert upload("documents").status_code == 200
        assert api.get("/api/v1/chunks/documents").json()["document_count"] == 1
        assert api.get("/api/v1/chunks/documents/api-doc").json()["total_chunks"] == 1
        hit = api.post("/api/v1/chunks/search", json={"query": "vacation"}).json()["results"][0]
        assert hit["document_id"] == "api-doc" and hit["chunk_id"]
        assert api.delete("/api/v1/chunks/documents/api-doc").json()["deleted_chunks"] == 1
        assert api.delete("/api/v1/chunks/documents/api-doc").status_code == 404


def test_upload_cleanup_and_size_limit(harness):
    from starlette.datastructures import UploadFile

    from ai_service.processing_api import read_upload

    spool = BytesIO(b"large text")
    file = UploadFile(filename="p.txt", file=spool)
    with pytest.raises(ProcessingError):
        read_upload(file, "doc", Settings(max_upload_bytes=2))
    assert spool.closed


def test_qdrant_failure_propagates_safely(harness):
    service, *_ = harness
    with patch.object(
        service.client, "collection_exists", side_effect=httpx.ConnectError("secret")
    ):
        with pytest.raises(VectorStoreError, match="Cannot connect"):
            service.index_file(extracted(), ChunkOptions())


def test_chunk_collection_compatibility_never_recreates(harness):
    service, *_ = harness
    service.index_file(extracted(), ChunkOptions())
    service.settings.embedding_model = "other-model"
    fresh = QdrantChunkService(service.provider, service.client)
    with pytest.raises(VectorStoreError, match="Incompatible"):
        fresh.collection_info()
    assert service.client.count(service.collection).count == 1


def test_empty_search_skips_query_embedding(harness):
    service, calls, *_ = harness
    assert service.search(PersistentSearchInput(query="anything"))["results"] == []
    assert len(calls) == 1  # Only compatibility probe.


def test_upload_error_statuses(harness):
    service, _, _, transport = harness
    service.settings.max_upload_bytes = 3
    with TestClient(create_app(service.settings, transport, service.client)) as api:
        for filename, data, status in [
            ("p.txt", b"1234", 413),
            ("p.csv", b"a", 415),
            ("p.pdf", b"bad", 422),
            ("p.txt", b" ", 422),
        ]:
            result = api.post(
                "/api/v1/chunks/preview/text",
                files={"file": (filename, data)},
                data={"document_id": "test"},
            )
            assert result.status_code == status
