"""Multipart file endpoints. Uploaded spool files are always closed."""

import json
from typing import Annotated

from fastapi import APIRouter, File, Form, Query, Request, UploadFile
from pydantic import ValidationError

from ai_service.processing import ChunkOptions, ProcessingError, chunk_document, extract_document
from ai_service.qdrant_schemas import PersistentSearchInput

router = APIRouter(prefix="/api/v1/chunks", tags=["Document processing"])


def options_for(settings, size=None, overlap=None, strategy=None):
    try:
        return ChunkOptions(
            chunk_size=size if size is not None else settings.chunk_size,
            chunk_overlap=overlap if overlap is not None else settings.chunk_overlap,
            chunking_strategy=strategy if strategy is not None else settings.chunking_strategy,
        )
    except ValidationError as exc:
        raise ProcessingError(str(exc)) from exc


def read_upload(file, document_id, settings):
    try:
        return extract_document(
            file.file.read(settings.max_upload_bytes + 1),
            file.filename or "",
            document_id,
            settings,
        )
    finally:
        file.file.close()


@router.post("/preview/text")
def preview_text(
    request: Request, file: Annotated[UploadFile, File()], document_id: Annotated[str, Form()]
):
    return read_upload(file, document_id, request.app.state.provider.settings)


@router.post("/preview/chunks")
@router.post("/documents")
def process_file(
    request: Request,
    file: Annotated[UploadFile, File()],
    document_id: Annotated[str, Form()],
    metadata: Annotated[str, Form()] = "{}",
    chunk_size: Annotated[int | None, Form()] = None,
    chunk_overlap: Annotated[int | None, Form()] = None,
    chunking_strategy: Annotated[str | None, Form()] = None,
):
    settings = request.app.state.provider.settings
    document = read_upload(file, document_id, settings)
    options = options_for(settings, chunk_size, chunk_overlap, chunking_strategy)
    if request.url.path.endswith("/preview/chunks"):
        return {
            "document": document.model_dump(),
            "options": options.model_dump(),
            "chunks": [
                c.model_dump()
                for c in chunk_document(document, options, settings.max_document_chunks)
            ],
        }
    try:
        parsed_metadata = json.loads(metadata)
        return request.app.state.chunks.index_file(document, options, parsed_metadata)
    except (ValueError, TypeError) as exc:
        raise ProcessingError(
            "Metadata must be a valid JSON object with valid department/category"
        ) from exc


@router.get("/documents")
def documents(request: Request, limit: int = Query(20, ge=1, le=64), offset: int = Query(0, ge=0)):
    return request.app.state.chunks.list_documents(limit, offset)


@router.get("/documents/{document_id}")
def document_chunks(document_id: str, request: Request):
    return request.app.state.chunks.document_chunks(document_id)


@router.delete("/documents/{document_id}")
def delete_document(document_id: str, request: Request):
    return request.app.state.chunks.delete(document_id)


@router.get("/collection")
def collection(request: Request):
    return request.app.state.chunks.collection_info()


@router.post("/search")
def search(body: PersistentSearchInput, request: Request):
    return request.app.state.chunks.search(body)
