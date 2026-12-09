from pydantic import BaseModel, ConfigDict, Field, field_validator

from ai_service.schemas import ExecutionMetrics, SingleInput, Text, validate_text


class Document(SingleInput):
    model_config = ConfigDict(extra="forbid", frozen=True)
    id: str = Field(strict=True, min_length=1, max_length=128)

    _validate_id = field_validator("id")(validate_text)


class IndexInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    documents: list[Document] = Field(min_length=1, max_length=64)

    @field_validator("documents")
    @classmethod
    def unique_ids(cls, documents: list[Document]) -> list[Document]:
        if len({document.id for document in documents}) != len(documents):
            raise ValueError("Document identifiers must be unique")
        return documents


class CompareInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text_a: Text
    text_b: Text

    _validate_texts = field_validator("text_a", "text_b")(validate_text)


class SearchInput(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    query: Text
    top_k: int | None = Field(default=None, strict=True, ge=1, le=64)
    min_similarity: float | None = Field(default=None, strict=True, ge=-1, le=1)

    _validate_query = field_validator("query")(validate_text)


class OperationMetrics(BaseModel):
    execution_ms: float
    similarity_ms: float | None
    embedded_texts: int
    embedding: ExecutionMetrics | None


class Comparison(BaseModel):
    model: str
    dimensions: int
    similarity: float
    metrics: OperationMetrics


class IndexListing(BaseModel):
    model: str | None
    dimensions: int | None
    count: int
    documents: list[Document]


class IndexResult(IndexListing):
    reused_documents: int
    metrics: OperationMetrics


class SearchHit(Document):
    similarity: float
    rank: int


class SearchResult(BaseModel):
    query: str
    model: str | None
    dimensions: int | None
    indexed_documents: int
    top_k: int
    min_similarity: float
    results: list[SearchHit]
    metrics: OperationMetrics
