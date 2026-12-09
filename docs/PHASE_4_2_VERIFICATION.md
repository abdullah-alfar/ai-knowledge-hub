# Phase 4.2 verification — 2026-12-02

## Automated checks (no real model)

Python 3.12.3; `uv run pytest`, `uv run ruff check .`, and
`uv run ruff format --check .` from `python-ai-service/`.

**114 tests passed**, including all 58 unchanged Phase 4.1 tests. Ruff lint and
format checks passed. Automated provider calls use HTTPX mock transports and
synthetic vectors only. Tests cover identical/orthogonal/opposite vectors,
dimension and numeric validation, zero vectors, extreme coordinate magnitudes,
ranking, top-k, inclusive thresholds, empty indexes, embedding reuse, task prefixes,
model/dimension mismatch rejection, atomic replacement, and the REST lifecycle.
One upstream Starlette TestClient/HTTPX deprecation warning remains unsuppressed.
These tests do not measure model performance or prove retrieval quality.

## Actual Ollama execution (separate from tests)

The examples called local Ollama directly, without FastAPI. The configured model
was `nomic-embed-text` (`nomic-embed-text:latest`, installed ID `0a109f422b47`).
All returned vectors had **768 dimensions**. Requests specified `num_gpu: 0`;
`ollama ps` showed **100% CPU**, 2048 context, and the llamacpp runner.
Document and query task prefixes were applied. No generated answer was requested.

Commands from `python-ai-service/`:

```bash
uv run python examples/cosine_similarity.py
uv run python examples/compare_texts.py
uv run python examples/semantic_search.py \
  --query 'How do I recover my account password?' \
  --query 'How do I save a copy of the MariaDB database?' \
  --query 'How many vacation days do employees get?' --top-k 3
```

The math-only example returned 1, 0, -1 for identical, orthogonal, and opposite
coordinates. These are explicit math examples, not model embeddings.

Actual model text comparisons:

| Pair | Cosine score | Operation ms | Embedding ms | Python cosine ms |
| --- | --- | --- | --- | --- |
| Password reset / forgotten password account recovery | 0.783612 | 294.822 | 294.308 | 0.471 |
| Password reset / twenty days annual leave | 0.452809 | 32.645 | 32.187 | 0.416 |

The first comparison included model loading (Ollama load duration 257,182,768 ns).
The unrelated pair still scored positively; these numbers are not probabilities.
Full texts and metrics: [phase-4.2-comparisons.json](phase-4.2-comparisons.json).

Six documents were embedded in one batch: **142.112 ms** operation time,
**141.975 ms** provider time, Ollama total duration **137,932,631 ns**, 216 prompt
tokens. Subsequent searches embedded only one query each:

| Query | Rank 1 ID | Score | Operation ms | Embedding ms | Python scoring/ranking ms |
| --- | --- | --- | --- | --- | --- |
| How do I recover my account password? | it-password | 0.752348 | 18.475 | 16.396 | 2.027 |
| How do I save a copy of the MariaDB database? | db-backup | 0.784257 | 19.557 | 16.861 | 2.644 |
| How many vacation days do employees get? | hr-leave | 0.835746 | 18.499 | 15.948 | 2.504 |

[phase-4.2-search.json](phase-4.2-search.json) preserves all top-three results,
original texts, ranks, real scores and metrics. These are observations from this
small collection, not a general evaluation or performance guarantee.

## Actual REST checks

A temporary Uvicorn process on `127.0.0.1:8012` received real HTTPX requests, with
real Ollama inference. Health, empty listing, index, repeat index, list, search,
compare, clear and empty search all returned HTTP 200.

Re-indexing the same six documents reported `reused_documents: 6`,
`embedded_texts: 0`, `embedding: null`, and measured **0.029 ms** operation time.
No model duration was invented for that operation. Searching for the password
query with `top_k: 2` and `min_similarity: 0.7` returned only `it-password` with
score **0.752348**, operation **19.868 ms**, provider **17.431 ms**, and Python
scoring/ranking **2.377 ms**. Clearing removed six documents; the subsequent
empty-index search returned no hits with zero embedded texts and null inference
metrics.

Complete captured responses: [phase-4.2-api.json](phase-4.2-api.json).
The temporary verification server was stopped afterward. Timings vary by machine,
model loading, inputs and run. Phase 4.1 evidence remains in
[VERIFICATION.md](VERIFICATION.md) and [real-execution.json](real-execution.json).
