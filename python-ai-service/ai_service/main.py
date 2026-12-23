from contextlib import asynccontextmanager
from secrets import compare_digest
from uuid import UUID

import httpx
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from qdrant_client import QdrantClient

from ai_service.agent_api import router as agent_router
from ai_service.chunk_store import QdrantChunkService
from ai_service.config import Settings
from ai_service.evaluation_api import evaluation_router
from ai_service.llm_provider import OllamaLLMProvider
from ai_service.processing import ProcessingError
from ai_service.processing_api import router
from ai_service.provider import OllamaEmbeddingProvider, ProviderError
from ai_service.qdrant_runtime import make_qdrant_client
from ai_service.qdrant_schemas import (
    PersistentDocument,
    PersistentIndexInput,
    PersistentSearchInput,
)
from ai_service.qdrant_store import QdrantDocumentService, VectorStoreError
from ai_service.rag_api import router as rag_router
from ai_service.rag_service import RagService
from ai_service.schemas import BatchEmbeddings, BatchInput, SingleEmbedding, SingleInput
from ai_service.search import SearchInputError, SemanticSearchService
from ai_service.search_schemas import (
    CompareInput,
    Comparison,
    IndexInput,
    IndexListing,
    IndexResult,
    SearchInput,
    SearchResult,
)
from ai_service.tools_api import router as tools_router


def create_app(
    settings: Settings | None = None,
    transport: httpx.BaseTransport | None = None,
    qdrant_client: QdrantClient | None = None,
):
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        with httpx.Client(transport=transport) as client:
            app.state.provider = OllamaEmbeddingProvider(settings, client)
            app.state.search = SemanticSearchService(app.state.provider)
            persistent_client = qdrant_client or make_qdrant_client(settings)
            app.state.qdrant = QdrantDocumentService(app.state.provider, persistent_client)
            app.state.chunks = QdrantChunkService(app.state.provider, persistent_client)
            app.state.rag = RagService(app.state.chunks, OllamaLLMProvider(settings, client))
            try:
                yield
            finally:
                if qdrant_client is None:
                    persistent_client.close()

    app = FastAPI(title="AI Knowledge Hub — RAG Pipeline", version="0.6.0", lifespan=lifespan)

    @app.middleware("http")
    async def internal_auth(request: Request, call_next):
        # Local/test can retain the earlier standalone API without a configured key.
        # Staging/production reject missing configuration during Settings validation.
        if request.url.path != "/health" and settings.ai_service_api_key is not None:
            expected = "Bearer " + settings.ai_service_api_key.get_secret_value()
            supplied = request.headers.get("authorization", "")
            if not compare_digest(supplied.encode(), expected.encode()):
                return JSONResponse(
                    status_code=401,
                    content={"detail": "Invalid service credentials"},
                    headers={"WWW-Authenticate": "Bearer"},
                )
        return await call_next(request)

    app.include_router(router)
    app.include_router(rag_router)
    app.include_router(evaluation_router(settings))
    app.include_router(tools_router)
    app.include_router(agent_router)

    @app.exception_handler(ProcessingError)
    async def processing_error_handler(request: Request, exc: ProcessingError):
        return JSONResponse(status_code=exc.status_code, content={"detail": str(exc)})

    @app.exception_handler(SearchInputError)
    async def search_input_error_handler(request: Request, exc: SearchInputError):
        return JSONResponse(status_code=422, content={"detail": str(exc)})

    @app.exception_handler(VectorStoreError)
    @app.exception_handler(ProviderError)
    async def provider_error_handler(request: Request, exc: ProviderError):
        return JSONResponse(status_code=exc.status_code, content={"detail": str(exc)})

    @app.get("/health")
    def health():
        # Liveness only: no expensive inference or implication of model readiness.
        return {"status": "ok", "service": "ai-knowledge-hub", "check": "liveness"}

    @app.get("/internal/dashboard")
    def dashboard_status():
        # Read-only probes; no inference, collection creation, or credentials in responses.
        services = {"python": True, "qdrant": False, "ollama": False}
        dimensions = None
        with httpx.Client(timeout=3, transport=transport) as probe:
            try:
                response = probe.get(f"{str(settings.ollama_base_url).rstrip('/')}/api/tags")
                response.raise_for_status()
                names = {m["name"] for m in response.json()["models"]}
                required = (settings.embedding_model, settings.generation_model)
                services["ollama"] = all(n in names or f"{n}:latest" in names for n in required)
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                pass
            try:
                headers = {}
                if settings.qdrant_api_key:
                    headers["api-key"] = settings.qdrant_api_key.get_secret_value()
                base = str(settings.qdrant_url).rstrip("/")
                response = probe.get(f"{base}/collections", headers=headers)
                response.raise_for_status()
                services["qdrant"] = True
                info = probe.get(
                    f"{base}/collections/{settings.qdrant_chunk_collection}", headers=headers
                )
                if info.is_success:
                    dimensions = info.json()["result"]["config"]["params"]["vectors"]["size"]
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                pass
        return {
            "embedding_model": settings.embedding_model,
            "generation_model": settings.generation_model,
            # Name only, so isolated tooling (agent:evaluate) can refuse a shared collection.
            "chunk_collection": settings.qdrant_chunk_collection,
            "dimensions": dimensions,
            "min_similarity": settings.rag_min_similarity,
            "top_k": settings.rag_top_k,
            "max_context_tokens": settings.rag_max_context_tokens,
            "context_window": settings.generation_context_window,
            "temperature": settings.generation_temperature,
            "top_p": settings.generation_top_p,
            "max_output_tokens": settings.generation_max_output_tokens,
            "services": services,
        }

    @app.post("/api/v1/embeddings", response_model=SingleEmbedding)
    def single_embedding(body: SingleInput, request: Request):
        return request.app.state.provider.embed(body.text)

    @app.post("/api/v1/embeddings/batch", response_model=BatchEmbeddings)
    def batch_embeddings(body: BatchInput, request: Request):
        return request.app.state.provider.embed_batch(body.texts)

    @app.post("/api/v1/similarity", response_model=Comparison)
    def compare_texts(body: CompareInput, request: Request):
        return request.app.state.search.compare(body.text_a, body.text_b)

    @app.post("/api/v1/documents", response_model=IndexResult)
    def index_documents(body: IndexInput, request: Request):
        return request.app.state.search.index(body.documents)

    @app.get("/api/v1/documents", response_model=IndexListing)
    def list_documents(request: Request):
        return request.app.state.search.list_documents()

    @app.delete("/api/v1/documents")
    def clear_documents(request: Request):
        return {"cleared_documents": request.app.state.search.clear()}

    @app.post("/api/v1/search", response_model=SearchResult)
    def search_documents(body: SearchInput, request: Request):
        return request.app.state.search.search(body.query, body.top_k, body.min_similarity)

    @app.get("/api/v1/qdrant/collection")
    @app.post("/api/v1/qdrant/collection")
    def collection_information(request: Request):
        return request.app.state.qdrant.collection_info()

    @app.post("/api/v1/qdrant/documents")
    def persistent_index(body: PersistentIndexInput, request: Request):
        return request.app.state.qdrant.index(body.documents)

    @app.get("/api/v1/qdrant/documents")
    def persistent_listing(
        request: Request,
        limit: int = Query(default=20, ge=1, le=64),
        offset: UUID | None = None,
    ):
        return request.app.state.qdrant.list_documents(limit, str(offset) if offset else None)

    @app.get("/api/v1/qdrant/documents/{document_id}")
    def persistent_document(document_id: str, request: Request):
        return request.app.state.qdrant.get(document_id)

    @app.put("/api/v1/qdrant/documents/{document_id}")
    def persistent_update(document_id: str, body: PersistentDocument, request: Request):
        if document_id != body.id:
            raise HTTPException(
                status_code=422, detail="Path and body document identifiers must match"
            )
        return request.app.state.qdrant.index([body], require_existing=True)

    @app.delete("/api/v1/qdrant/documents/{document_id}")
    def persistent_delete(document_id: str, request: Request):
        return request.app.state.qdrant.delete(document_id)

    @app.post("/api/v1/qdrant/search")
    def persistent_search(body: PersistentSearchInput, request: Request):
        return request.app.state.qdrant.search(body)

    return app


app = create_app()
