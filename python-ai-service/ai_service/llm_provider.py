"""Direct non-streaming Ollama chat calls; independent of embedding generation."""

from time import perf_counter

import httpx

from ai_service.provider import ProviderError
from ai_service.rag_schemas import OllamaChatResponse, OllamaToolResponse


class GenerationError(ProviderError):
    def __init__(self, message, status_code, execution_ms):
        super().__init__(message, status_code)
        self.execution_ms = execution_ms


class OllamaLLMProvider:
    def __init__(self, settings, client: httpx.Client):
        self.settings = settings
        self.client = client

    def generate(self, messages, schema=None):
        settings = self.settings
        body = {
            "model": settings.generation_model,
            "messages": messages,
            "stream": False,
            "options": {
                "temperature": settings.generation_temperature,
                "top_p": settings.generation_top_p,
                "num_predict": settings.generation_max_output_tokens,
                "num_ctx": settings.generation_context_window,
                "num_gpu": settings.ollama_num_gpu,
            },
        }
        if schema is not None:
            body["format"] = schema
        start = perf_counter()
        error, status = None, 502
        try:
            response = self.client.post(
                f"{str(settings.ollama_base_url).rstrip('/')}/api/chat",
                json=body,
                timeout=settings.generation_timeout_seconds,
            )
            response.raise_for_status()
            result = OllamaChatResponse.model_validate(response.json())
            if not result.model.strip() or not result.message.content.strip():
                raise ValueError("Blank generation response")
            # Ollama may expand an omitted tag to :latest.
            requested = settings.generation_model
            if result.model != requested and result.model != f"{requested}:latest":
                raise ValueError("Unexpected generation model")
        except httpx.TimeoutException:
            error, status = "Ollama generation request timed out", 504
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                error = "Generation model unavailable; install the configured Ollama model"
            else:
                error = f"Ollama generation request failed (HTTP {exc.response.status_code})"
        except httpx.RequestError:
            error, status = "Cannot reach Ollama generation provider", 503
        except ValueError:
            error = "Ollama returned an invalid generation response"
        elapsed = (perf_counter() - start) * 1000
        if error is not None:
            raise GenerationError(error, status, elapsed)
        return {
            "content": result.message.content,
            "done_reason": result.done_reason,
            "model": result.model,
            "metrics": {
                "execution_ms": elapsed,
                "input_tokens": result.prompt_eval_count,
                "output_tokens": result.eval_count,
                "ollama_total_duration_ns": result.total_duration,
                "ollama_load_duration_ns": result.load_duration,
                "ollama_prompt_eval_duration_ns": result.prompt_eval_duration,
                "ollama_eval_duration_ns": result.eval_duration,
            },
        }

    def chat_tools(self, messages, tools, timeout=None):
        """Native Ollama tool calling. Returns raw, still-untrusted tool calls and content."""
        settings = self.settings
        if timeout is None:
            timeout = settings.generation_timeout_seconds
        body = {
            "model": settings.generation_model,
            "messages": messages,
            "tools": tools,
            "stream": False,
            "options": {
                "temperature": settings.generation_temperature,
                "top_p": settings.generation_top_p,
                "num_predict": settings.generation_max_output_tokens,
                "num_ctx": settings.generation_context_window,
                "num_gpu": settings.ollama_num_gpu,
            },
        }
        start = perf_counter()
        error, status = None, 502
        try:
            response = self.client.post(
                f"{str(settings.ollama_base_url).rstrip('/')}/api/chat",
                json=body,
                timeout=timeout,
            )
            response.raise_for_status()
            result = OllamaToolResponse.model_validate(response.json())
            requested = settings.generation_model
            if result.model != requested and result.model != f"{requested}:latest":
                raise ValueError("Unexpected generation model")
        except httpx.TimeoutException:
            error, status = "Ollama tool selection request timed out", 504
        except httpx.HTTPStatusError as exc:
            error = f"Ollama tool selection request failed (HTTP {exc.response.status_code})"
        except httpx.RequestError:
            error, status = "Cannot reach Ollama generation provider", 503
        except ValueError:
            error = "Ollama returned an invalid tool selection response"
        elapsed = (perf_counter() - start) * 1000
        if error is not None:
            raise GenerationError(error, status, elapsed)
        return {
            "tool_calls": [call.function.model_dump() for call in result.message.tool_calls or []],
            "content": result.message.content,
            "model": result.model,
            "metrics": {
                "execution_ms": elapsed,
                "input_tokens": result.prompt_eval_count,
                "output_tokens": result.eval_count,
                "ollama_load_duration_ns": result.load_duration,
            },
        }
