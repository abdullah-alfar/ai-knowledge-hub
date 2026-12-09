"""RAG entry points; previews retrieve context but never generate answers."""

from fastapi import APIRouter, Request

from ai_service.rag_schemas import RagPreview, RagRequest, RagResponse

router = APIRouter(prefix="/rag", tags=["RAG"])


@router.post("/ask", response_model=RagResponse)
def ask(body: RagRequest, request: Request):
    return request.app.state.rag.ask(body)


@router.post("/preview", response_model=RagPreview)
def preview(body: RagRequest, request: Request):
    return request.app.state.rag.preview(body)
