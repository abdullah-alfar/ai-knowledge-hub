import math
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StrictFloat, StrictInt, field_validator

# Whitespace-only inputs fail validation; valid text is passed to Ollama unchanged.
Text = Annotated[str, Field(strict=True, min_length=1, max_length=32_000)]
Counter = Annotated[StrictInt, Field(ge=0)]


def validate_text(value: str) -> str:
    if not value.strip():
        raise ValueError("Text must contain non-whitespace characters")
    return value


class SingleInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Text

    _validate_text = field_validator("text")(validate_text)


class BatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    texts: list[Text] = Field(min_length=1, max_length=64)

    @field_validator("texts")
    @classmethod
    def validate_texts(cls, values: list[str]) -> list[str]:
        for value in values:
            validate_text(value)
        return values


class OllamaResponse(BaseModel):
    """Validate the external response before exposing it to callers."""

    model_config = ConfigDict(allow_inf_nan=False)
    model: str = Field(strict=True, min_length=1)
    embeddings: list[list[StrictFloat]] = Field(min_length=1)
    total_duration: Counter | None = None
    load_duration: Counter | None = None
    prompt_eval_count: Counter | None = None

    @field_validator("model")
    @classmethod
    def validate_model(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Missing model identifier")
        return value

    @field_validator("embeddings")
    @classmethod
    def validate_vectors(cls, vectors: list[list[float]]) -> list[list[float]]:
        dimension = len(vectors[0])
        if dimension == 0:
            raise ValueError("Vectors must not be empty")
        for vector in vectors:
            if len(vector) != dimension:
                raise ValueError("Vector dimensions must be consistent")
            if not all(math.isfinite(number) for number in vector):
                raise ValueError("Vector numbers must be finite")
            if not any(number != 0 for number in vector):
                raise ValueError("Zero vectors are invalid embeddings")
        return vectors


class ExecutionMetrics(BaseModel):
    # Locally measured elapsed time for the HTTP call and response validation.
    execution_ms: float
    # Provider values are passed through in their original units, or null if absent.
    ollama_total_duration_ns: int | None
    ollama_load_duration_ns: int | None
    ollama_prompt_eval_count: int | None


class SingleEmbedding(BaseModel):
    model: str
    dimensions: int
    vector: list[float]
    metrics: ExecutionMetrics


class BatchEmbeddings(BaseModel):
    model: str
    dimensions: int
    vectors: list[list[float]]
    metrics: ExecutionMetrics
