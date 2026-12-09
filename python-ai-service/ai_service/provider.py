from time import perf_counter

import httpx
from pydantic import ValidationError

from ai_service.config import Settings
from ai_service.schemas import (
    BatchEmbeddings,
    BatchInput,
    ExecutionMetrics,
    OllamaResponse,
    SingleEmbedding,
    SingleInput,
)


class ProviderError(Exception):
    """An upstream failure with a safe public message."""

    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


class OllamaEmbeddingProvider:
    def __init__(self, settings: Settings, client: httpx.Client):
        self.settings = settings
        self.client = client

    def embed(self, text: str) -> SingleEmbedding:
        # Standalone calls get the same validation as REST requests.
        request = SingleInput(text=text)
        result = self.embed_batch([request.text])
        return SingleEmbedding(
            model=result.model,
            dimensions=result.dimensions,
            vector=result.vectors[0],
            metrics=result.metrics,
        )

    def embed_batch(self, texts: list[str]) -> BatchEmbeddings:
        request = BatchInput(texts=texts)
        url = f"{str(self.settings.ollama_base_url).rstrip('/')}/api/embed"
        start = perf_counter()
        try:
            response = self.client.post(
                url,
                json={
                    "model": self.settings.embedding_model,
                    "input": request.texts,
                    # Reject oversized context instead of silently discarding user text.
                    "truncate": False,
                    "options": {"num_gpu": self.settings.ollama_num_gpu},
                },
                timeout=self.settings.request_timeout_seconds,
            )
            response.raise_for_status()
        except httpx.TimeoutException as exc:
            raise ProviderError("Ollama embedding request timed out", 504) from exc
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status == 404:
                message = "Ollama returned 404; check the base URL and install the configured model"
            elif status == 400:
                message = "Ollama rejected the input; check model support and context length"
            else:
                message = f"Ollama embedding request failed (HTTP {status})"
            raise ProviderError(message) from exc
        except httpx.RequestError as exc:
            raise ProviderError("Cannot reach Ollama", 503) from exc

        try:
            result = OllamaResponse.model_validate(response.json())
        except (ValueError, ValidationError) as exc:
            raise ProviderError("Ollama returned an invalid embedding response") from exc
        if len(result.embeddings) != len(request.texts):
            raise ProviderError("Ollama returned a different number of vectors than input texts")

        elapsed_ms = (perf_counter() - start) * 1000
        return BatchEmbeddings(
            model=result.model,
            dimensions=len(result.embeddings[0]),
            vectors=result.embeddings,
            metrics=ExecutionMetrics(
                execution_ms=elapsed_ms,
                ollama_total_duration_ns=result.total_duration,
                ollama_load_duration_ns=result.load_duration,
                ollama_prompt_eval_count=result.prompt_eval_count,
            ),
        )
