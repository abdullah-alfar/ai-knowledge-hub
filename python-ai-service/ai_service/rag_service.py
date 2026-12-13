"""Optional query optimization and extractive compression around existing RAG."""

from contextlib import closing, contextmanager
from time import perf_counter

import httpx
from pydantic import ValidationError

from ai_service.chunk_store import QdrantChunkService
from ai_service.citation_validator import validate_citations
from ai_service.config import Settings
from ai_service.context_builder import build_context
from ai_service.context_compressor import compress_hits
from ai_service.llm_provider import GenerationError, OllamaLLMProvider
from ai_service.multi_query import retrieve_queries
from ai_service.prompt_builder import PROMPT_VERSION, output_schema
from ai_service.provider import OllamaEmbeddingProvider
from ai_service.qdrant_runtime import make_qdrant_client
from ai_service.query_optimization import optimize_queries
from ai_service.rag_schemas import GeneratedAnswer, RagMetrics, RagPreview, RagRequest, RagResponse
from ai_service.retrieval import RetrievalService
from ai_service.search import SearchInputError


class RagService:
    def __init__(self, chunks, llm):
        self.chunks = chunks
        self.llm = llm
        self.settings = llm.settings
        self.retrieval = RetrievalService(chunks) if chunks is not None else None

    def configured(self, request):
        overrides = {}
        for name in ("temperature", "top_p", "max_output_tokens"):
            value = getattr(request, name)
            if value is not None:
                overrides[f"generation_{name}"] = value
        if not overrides:
            return self
        # Validate the complete settings, including output/context budget constraints.
        try:
            settings = Settings.model_validate({**self.settings.model_dump(), **overrides})
        except ValidationError as exc:
            raise SearchInputError(
                "Generation options do not fit the configured context window."
            ) from exc
        configured = RagService(self.chunks, OllamaLLMProvider(settings, self.llm.client))
        # Reuse the lazy CPU model across generation overrides.
        configured.retrieval = self.retrieval
        return configured

    def preview(self, request: RagRequest) -> RagPreview:
        configured = self.configured(request)
        if configured is not self:
            return configured.preview(
                request.model_copy(
                    update={"temperature": None, "top_p": None, "max_output_tokens": None}
                )
            )
        start = perf_counter()
        request = RagRequest.model_validate(request)
        settings = self.settings
        optimization = optimize_queries(request, self.llm)
        result = retrieve_queries(self.retrieval, request, optimization["effective_queries"])
        original = build_context(
            request.question,
            result["results"],
            settings,
            request.max_context_tokens or settings.rag_max_context_tokens,
            None,
        )
        hits, compression = compress_hits(
            request.question,
            result["results"],
            self.chunks.provider,
            request,
            query_vector=result.get("original_query_vector"),
        )
        selected = build_context(
            request.question,
            hits,
            settings,
            request.max_context_tokens
            if request.max_context_tokens is not None
            else settings.rag_max_context_tokens,
            None,  # Cosine threshold was applied only to semantic retrieval.
        )
        compression["original_context_characters"] = len(original["context"])
        compression["selected_context_characters"] = len(selected["context"])
        source_ids = {s.chunk_id: s.source_id for s in selected["sources"]}
        for chunk in compression["chunks"]:
            chunk["source_id"] = source_ids.get(chunk["chunk_id"])
        metrics = result["metrics"]

        return RagPreview(
            question=request.question,
            prompt_version=PROMPT_VERSION,
            generation_model=settings.generation_model,
            query_optimization=optimization,
            per_query_retrieval=result.get("per_query", []),
            compression=compression,
            original_context=original["context"],
            retrieved_chunks=result["results"],
            retrieval_stages=result["stages"],
            **selected,
            metrics=RagMetrics(
                optimization=optimization,
                compression=compression,
                optimization_llm_calls=optimization["llm_calls"],
                retrieved_chunks=len(result["results"]),
                selected_chunks=len(selected["sources"]),
                excluded_chunks=len(selected["excluded"]),
                embedding_ms=metrics["embedding_ms"],
                retrieval_ms=metrics["total_retrieval_ms"],
                **{
                    key: metrics[key]
                    for key in (
                        "semantic_retrieval_ms",
                        "bm25_ms",
                        "rrf_ms",
                        "rerank_ms",
                        "reranker_load_ms",
                        "total_retrieval_ms",
                        "candidate_count",
                        "final_selected_count",
                        "retrieval_strategy",
                    )
                },
                execution_ms=(perf_counter() - start) * 1000,
                retrieval=metrics,
            ),
        )

    def ask(self, request: RagRequest) -> RagResponse:
        configured = self.configured(request)
        if configured is not self:
            return configured.ask(
                request.model_copy(
                    update={"temperature": None, "top_p": None, "max_output_tokens": None}
                )
            )
        start = perf_counter()
        preview = self.preview(request)
        preview.metrics.inspection = {
            "per_query_retrieval": preview.per_query_retrieval,
            "retrieval_stages": preview.retrieval_stages,
            "original_context": preview.original_context,
            "context": preview.context,
            "messages": preview.messages,
        }
        response = RagResponse(
            context=preview.context,
            messages=preview.messages,
            retrieval_stages=preview.retrieval_stages,
            query_optimization=preview.query_optimization,
            per_query_retrieval=preview.per_query_retrieval,
            compression=preview.compression,
            original_context=preview.original_context,
            question=preview.question,
            answer="The retrieved documents do not provide enough information to answer.",
            status="insufficient_context",
            sources=preview.sources,
            metrics=preview.metrics,
            token_budget=preview.token_budget,
            prompt_version=PROMPT_VERSION,
        )
        if not preview.sources:
            response.metrics.execution_ms = (perf_counter() - start) * 1000
            return response
        try:
            response.metrics.answer_llm_calls = 1
            generated = self.llm.generate(preview.messages, output_schema())
        except GenerationError as exc:
            response.status = "generation_failed"
            response.answer = None
            response.error = str(exc)
            response.metrics.generation_ms = exc.execution_ms
            response.metrics.generation = {"error_http_status": exc.status_code}
        else:
            response.generation_model = generated["model"]
            metrics = generated["metrics"]
            response.metrics.generation = metrics
            response.metrics.generation_ms = metrics["execution_ms"]
            response.metrics.input_tokens = metrics["input_tokens"]
            response.metrics.output_tokens = metrics["output_tokens"]
            response.generated_output = generated["content"]
            try:
                if generated["done_reason"] == "length":
                    raise ValueError("Generation reached its output limit")
                actual_input = metrics["input_tokens"]
                if (
                    actual_input is not None
                    and actual_input + self.settings.generation_max_output_tokens
                    > self.settings.generation_context_window
                ):
                    raise ValueError("Provider-reported prompt exceeds the reserved context budget")
                answer = GeneratedAnswer.model_validate_json(generated["content"])
                response.cited_source_ids = validate_citations(answer, preview.sources)
                response.status = answer.status
                response.answer = answer.answer
            except ValueError as exc:
                response.status = "invalid_generated_output"
                response.answer = None
                # Validation errors can include raw document/model content; keep API errors safe.
                response.error = (
                    str(exc) if not hasattr(exc, "errors") else "Invalid generated answer schema"
                )
        response.metrics.execution_ms = (perf_counter() - start) * 1000
        return response


@contextmanager
def open_rag_service(settings=None):
    settings = settings or Settings()
    with httpx.Client() as http, closing(make_qdrant_client(settings)) as client:
        chunks = QdrantChunkService(OllamaEmbeddingProvider(settings, http), client)
        yield RagService(chunks, OllamaLLMProvider(settings, http))
