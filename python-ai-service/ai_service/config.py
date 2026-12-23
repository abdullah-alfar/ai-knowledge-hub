from pathlib import Path
from typing import Literal

from pydantic import Field, HttpUrl, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Resolve .env relative to the project, even when examples run from another directory.
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[1] / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        allow_inf_nan=False,
    )

    ollama_base_url: HttpUrl = HttpUrl("http://localhost:11434")
    app_environment: Literal["local", "test", "staging", "production"] = "local"
    ai_service_api_key: SecretStr | None = None
    embedding_model: str = Field(default="nomic-embed-text", min_length=1)
    request_timeout_seconds: float = Field(default=120, gt=0)
    ollama_num_gpu: int = Field(default=0, ge=0)
    search_top_k: int = Field(default=3, ge=1, le=64)
    search_min_similarity: float = Field(default=-1, ge=-1, le=1)
    # None selects model-aware defaults; an empty string explicitly disables a prefix.
    search_document_prefix: str | None = None
    search_query_prefix: str | None = None
    qdrant_url: HttpUrl = HttpUrl("http://localhost:6333")
    qdrant_api_key: SecretStr | None = None
    qdrant_collection: str = Field(default="ai_knowledge_hub", pattern=r"^[a-zA-Z0-9_-]+$")
    qdrant_timeout_seconds: float = Field(default=30, gt=0)

    @field_validator("embedding_model")
    @classmethod
    def model_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Embedding model must not be blank")
        return value.strip()

    qdrant_chunk_collection: str = Field(
        default="ai_knowledge_hub_chunks", pattern=r"^[a-zA-Z0-9_-]+$"
    )
    chunk_size: int = Field(default=1000, ge=1, le=30000)
    chunk_overlap: int = Field(default=100, ge=0)
    chunking_strategy: str = "recursive"
    max_upload_bytes: int = Field(default=10_000_000, ge=1)
    max_extracted_characters: int = Field(default=1_000_000, ge=1)
    max_document_chunks: int = Field(default=2000, ge=1)

    generation_model: str = Field(default="qwen2.5:3b", min_length=1)
    generation_temperature: float = Field(default=0.1, ge=0, le=2)
    generation_top_p: float = Field(default=0.9, gt=0, le=1)
    generation_max_output_tokens: int = Field(default=500, ge=1, le=32768)
    generation_context_window: int = Field(default=8192, ge=512, le=32768)
    generation_timeout_seconds: float = Field(default=180, gt=0)
    candidate_top_k: int = Field(default=20, ge=1, le=64)
    bm25_k1: float = Field(default=1.5, gt=0, le=10)
    bm25_b: float = Field(default=0.75, ge=0, le=1)
    rrf_k: int = Field(default=60, ge=1, le=10000)
    bm25_cache_directory: str = str(Path(__file__).resolve().parents[1] / ".cache/bm25")
    reranking_enabled: bool = False
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L6-v2"
    reranker_revision: str = "main"
    reranker_batch_size: int = Field(default=8, ge=1, le=32)
    reranker_threads: int = Field(default=4, ge=1, le=16)
    reranker_cache_directory: str | None = None
    reranker_local_files_only: bool = False
    query_rewriting_enabled: bool = False
    multi_query_enabled: bool = False
    query_count: int = Field(default=3, ge=1, le=5)
    max_query_count: int = Field(default=5, ge=1, le=5)
    optimization_max_output_tokens: int = Field(default=600, ge=64, le=2000)
    optimization_concurrency: int = Field(default=1, ge=1, le=4)
    optimization_batch_size: int = Field(default=16, ge=1, le=64)
    optimization_max_candidates: int = Field(default=64, ge=1, le=64)
    context_compression_enabled: bool = False
    compression_min_similarity: float = Field(default=0.35, ge=-1, le=1)
    compression_target_ratio: float = Field(default=0.6, gt=0, le=1)
    compression_min_sentences: int = Field(default=2, ge=1, le=32)
    compression_max_sentences: int = Field(default=256, ge=1, le=1024)
    rag_top_k: int = Field(default=5, ge=1, le=64)
    rag_min_similarity: float = Field(default=0.7, ge=-1, le=1)
    rag_max_context_tokens: int = Field(default=2000, ge=1, le=32768)
    # Read-only for the API; benchmark runs are written only by examples/run_benchmark.py.
    evaluation_runs_directory: str = str(Path(__file__).resolve().parents[1] / "evaluation/runs")

    @field_validator(
        "generation_model", "reranker_model", "reranker_revision", "bm25_cache_directory"
    )
    @classmethod
    def generation_model_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Model, revision and cache directory must not be blank")
        return value.strip()

    @model_validator(mode="after")
    def validate_processing(self):
        from ai_service.processing import ChunkOptions

        if self.query_count > self.max_query_count:
            raise ValueError("query_count must not exceed max_query_count")
        key = self.ai_service_api_key
        if key is not None and not key.get_secret_value().strip():
            raise ValueError("AI_SERVICE_API_KEY must not be blank when configured")
        if self.app_environment in {"production", "staging"} and key is None:
            raise ValueError("AI_SERVICE_API_KEY is required outside local/test environments")

        ChunkOptions(
            chunk_size=self.chunk_size,
            chunk_overlap=self.chunk_overlap,
            chunking_strategy=self.chunking_strategy,
        )
        if self.qdrant_chunk_collection == self.qdrant_collection:
            raise ValueError("Chunk collection must differ from Phase 4.3 collection")
        if self.generation_max_output_tokens >= self.generation_context_window:
            raise ValueError("Output token reservation must be smaller than the context window")
        return self
