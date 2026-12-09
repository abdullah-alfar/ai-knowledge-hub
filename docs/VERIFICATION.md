# Phase 4.1 verification — 2026-12-02

## Automated checks (no real model)

Python 3.12.3, `uv sync --locked`, followed by these commands in `python-ai-service/`:

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

58 tests passed. Ruff lint and formatting passed. Tests use synthetic vectors
and HTTPX mock transports only. They do not prove model quality or performance.
The installed Starlette emits one dependency deprecation warning about its HTTPX
TestClient adapter; the tests still pass. No warning is suppressed.

## Actual Ollama execution (separate from tests)

Installed `nomic-embed-text` with `ollama pull nomic-embed-text`. The provider sent
`options.num_gpu: 0`. `ollama ps` confirmed **100% CPU** inference.

All three standalone examples completed without a FastAPI dependency. The
inspection example returned a 768-dimensional vector; its measured execution was
535.323 ms including initial loading, with Ollama reporting 508,838,958 ns loading.
This was a separate call from the warm runs below.

Started Uvicorn temporarily on `127.0.0.1:8011` and sent actual HTTP requests:

| Real operation | Result | Locally measured execution |
| --- | --- | --- |
| Single standalone example | One 768-dimensional vector | 20.044 ms |
| Batch standalone example | Two 768-dimensional vectors | 34.847 ms |
| `GET /health` | HTTP 200, liveness | No model call |
| `POST /api/v1/embeddings` | HTTP 200, one 768-dimensional vector | 18.721 ms |
| `POST /api/v1/embeddings/batch` | HTTP 200, two 768-dimensional vectors | 28.543 ms |
| Single route with blank text | HTTP 422 | Rejected before model execution |

[real-execution.json](real-execution.json) contains the captured model identifiers,
coordinate previews, dimensions, measured metrics and CPU status from these runs.
Previews are excerpts of actual vectors; API responses and examples contain the
full vectors. Results vary with input, model version, loading state and hardware.
The temporary verification server was stopped after checking the endpoints.
