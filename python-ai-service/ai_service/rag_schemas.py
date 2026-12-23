"""Explicit contracts for retrieval, generation, preview and final answers."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator, model_validator

from ai_service.qdrant_schemas import MetadataFilter, PersistentSearchInput
from ai_service.schemas import Counter, validate_text


class RagRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    question: str = Field(min_length=1, max_length=4000)
    retrieval_strategy: Literal["semantic", "bm25", "hybrid"] = "semantic"
    candidate_top_k: int | None = Field(default=None, ge=1, le=64)
    final_top_k: int | None = Field(default=None, ge=1, le=64)
    bm25_k1: float | None = Field(default=None, gt=0, le=10)
    bm25_b: float | None = Field(default=None, ge=0, le=1)
    rrf_k: int | None = Field(default=None, ge=1, le=10000)
    reranking_enabled: bool | None = None
    query_rewriting_enabled: bool | None = None
    multi_query_enabled: bool | None = None
    query_count: int | None = Field(default=None, ge=1, le=5)
    context_compression_enabled: bool | None = None
    compression_min_similarity: float | None = Field(default=None, ge=-1, le=1)
    compression_target_ratio: float | None = Field(default=None, gt=0, le=1)
    compression_min_sentences: int | None = Field(default=None, ge=1, le=32)

    @model_validator(mode="after")
    def retrieval_limits(self):
        final = self.final_top_k or self.top_k
        if final and self.candidate_top_k and final > self.candidate_top_k:
            raise ValueError("final_top_k/top_k must not exceed candidate_top_k")
        return self

    top_k: int | None = Field(default=None, ge=1, le=64)
    min_similarity: float | None = Field(default=None, ge=-1, le=1)
    max_context_tokens: int | None = Field(default=None, ge=1, le=32768)
    temperature: float | None = Field(default=None, ge=0, le=2)
    top_p: float | None = Field(default=None, gt=0, le=1)
    max_output_tokens: int | None = Field(default=None, ge=1, le=32767)
    filters: MetadataFilter = Field(default_factory=MetadataFilter)
    document_id: str | None = Field(default=None, min_length=1, max_length=128)
    document_ids: list[str] | None = Field(default=None, max_length=1000)

    @field_validator("document_ids")
    @classmethod
    def valid_document_ids(cls, value):
        return PersistentSearchInput.valid_document_ids(value)

    _question_not_blank = field_validator("question")(validate_text)

    @field_validator("document_id")
    @classmethod
    def id_not_blank(cls, value):
        if value is not None:
            validate_text(value)
        return value


class GeneratedAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    status: Literal["answered", "insufficient_context"]
    answer: str = Field(min_length=1, max_length=16000)

    _answer_not_blank = field_validator("answer")(validate_text)


class Source(BaseModel):
    source_id: int
    document_id: str
    chunk_id: str
    filename: str
    page_number: int | None = None
    similarity: float | None
    text: str  # Exact original chunk; context_text may remove repeated overlap.
    context_text: str
    metadata: dict[str, JsonValue]


class ExcludedChunk(BaseModel):
    chunk_id: str
    reason: str


class TokenBudget(BaseModel):
    counting_method: str = "UTF-8 byte estimate; not model tokenizer counts"
    context_window: int
    reserved_output_tokens: int
    requested_context_tokens: int
    effective_context_tokens: int
    estimated_base_prompt_tokens: int
    estimated_context_tokens: int
    estimated_input_tokens: int
    estimated_total_tokens: int
    template_safety_tokens: int


class RagMetrics(BaseModel):
    retrieved_chunks: int
    selected_chunks: int
    excluded_chunks: int
    embedding_ms: float | None
    retrieval_ms: float
    optimization: dict[str, JsonValue] = Field(default_factory=dict)
    compression: dict[str, JsonValue] = Field(default_factory=dict)
    optimization_llm_calls: int = 0
    answer_llm_calls: int = 0
    inspection: dict[str, JsonValue] = Field(default_factory=dict)
    generation_ms: float | None = None
    semantic_retrieval_ms: float | None = None
    bm25_ms: float | None = None
    rrf_ms: float | None = None
    rerank_ms: float | None = None
    reranker_load_ms: float | None = None
    total_retrieval_ms: float | None = None
    candidate_count: int | None = None
    final_selected_count: int | None = None
    retrieval_strategy: str = "semantic"
    execution_ms: float
    input_tokens: int | None = None  # Actual Ollama values only.
    output_tokens: int | None = None
    retrieval: dict[str, JsonValue]
    generation: dict[str, JsonValue] | None = None


class OptimizationDetails(BaseModel):
    context: str = ""
    messages: list[dict[str, str]] = Field(default_factory=list)
    retrieval_stages: dict[str, list[dict[str, JsonValue]]] = Field(default_factory=dict)
    query_optimization: dict[str, JsonValue] = Field(default_factory=dict)
    per_query_retrieval: list[dict[str, JsonValue]] = Field(default_factory=list)
    compression: dict[str, JsonValue] = Field(default_factory=dict)
    original_context: str = ""


class RagPreview(OptimizationDetails):
    question: str
    prompt_version: str
    generation_model: str
    retrieval_stages: dict[str, list[dict[str, JsonValue]]] = Field(default_factory=dict)
    retrieved_chunks: list[dict[str, JsonValue]]
    sources: list[Source]
    excluded: list[ExcludedChunk]
    context: str
    messages: list[dict[str, str]]
    token_budget: TokenBudget
    metrics: RagMetrics


class RagResponse(OptimizationDetails):
    generation_model: str | None = None
    question: str
    answer: str | None
    status: Literal[
        "answered", "insufficient_context", "invalid_generated_output", "generation_failed"
    ]
    sources: list[Source]
    cited_source_ids: list[int] = Field(default_factory=list)
    metrics: RagMetrics
    token_budget: TokenBudget
    prompt_version: str
    error: str | None = None
    generated_output: str | None = None


class ChatMessage(BaseModel):
    role: Literal["assistant"]
    content: str = Field(strict=True, min_length=1)


class OllamaChatResponse(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    model: str = Field(strict=True, min_length=1)
    message: ChatMessage
    done: Literal[True]
    done_reason: str | None = None
    total_duration: Counter | None = None
    load_duration: Counter | None = None
    prompt_eval_duration: Counter | None = None
    eval_duration: Counter | None = None
    prompt_eval_count: Counter | None = None
    eval_count: Counter | None = None


class ToolFunction(BaseModel):
    # Name and arguments stay untrusted until validated against the tool allowlist.
    name: str = Field(strict=True, max_length=200)
    arguments: JsonValue = None


class ToolCall(BaseModel):
    function: ToolFunction


class ToolMessage(BaseModel):
    role: Literal["assistant"]
    content: str = ""
    tool_calls: list[ToolCall] | None = None


class OllamaToolResponse(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    model: str = Field(strict=True, min_length=1)
    message: ToolMessage
    done: Literal[True]
    load_duration: Counter | None = None
    prompt_eval_count: Counter | None = None
    eval_count: Counter | None = None
