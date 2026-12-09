# Phase 4.3 verification — 2026-12-02

Implemented Phase 4.3 only. Later roadmap phases remain unimplemented. Earlier
Phase 4.1/4.2 tests and routes are preserved. Qdrant was run **natively without
Docker**, following the user's updated instruction. The optional Compose file
was not started; container persistence is not claimed.

## Automated checks

From the project root:

```bash
RUN_QDRANT_INTEGRATION=1 uv run --project python-ai-service pytest python-ai-service/tests -q
uv run --project python-ai-service ruff check python-ai-service
uv run --project python-ai-service ruff format --check python-ai-service
```

Actual final results:

```text
144 passed, 2 warnings in 2.81s
All checks passed!
27 files already formatted
```

Of these, 143 are automated tests with mocked Ollama responses, including the
original 114 tests. New persistent tests use the official client's real local
in-memory engine with synthetic test vectors. One opt-in integration test uses
real networked Qdrant and real CPU Ollama embeddings. Without its environment
flag the default result is 143 passed, 1 skipped. Mock timings are not model
execution performance. Warnings concern upstream Starlette/HTTPX deprecation and
local Qdrant always using exact search; neither is a failed check.

The real integration test creates a unique `hub_integration_<uuid>` collection,
verifies indexing, reuse, ranking, filters, text update, deletion and new-client
reconnection, then deletes only that test-owned collection. It does not remove
the example collection. Automated tests cover compatibility refusal without
recreation, dimensions/model/prefix/distance, pagination, failures and safe errors.

## Real execution environment

See [captured environment](phase-4.3-environment.json): Python 3.12.3, Linux
x86_64, official Qdrant 1.20.3 (commit `0e7061a7`), official qdrant-client 1.20.0,
Ollama 0.40.19. Model: `nomic-embed-text:latest`, digest
`0a109f422b47e3a30ba2b10eca18548e944e8a23073ee3f3e947efcf3c45e59f`.
Actual output dimensions: **768**. `OLLAMA_NUM_GPU=0`; Ollama reported
`size_vram: 0`. No generative LLM, cloud model or fabricated vector was used.

The official musl binary runs with `qdrant/config.yaml`, binds to localhost and
stores data under `qdrant/storage/`. The GNU binary required newer host GLIBC,
so the documented commands use the portable musl release. Native dashboard
assets are absent; REST and the official Python client work normally.

## Actual indexing and retrieval

Six whole-text examples cover HR, IT support and MariaDB administration.
[Initial indexing](phase-4.3-index.json) embedded **6** documents:
168.238 ms total; 21.996 ms Qdrant SDK; 127.774 ms document/query embedding; 17.926 ms initial compatibility probe. Collection creation and dimension detection were captured
separately in [setup](phase-4.3-setup.json).

A [second Python process](phase-4.3-reuse.json) reused **6** stored embeddings:
33.775 ms total; 13.976 ms Qdrant SDK; no document/query embedding; 19.477 ms initial compatibility probe. A fresh process still performs one real compatibility probe;
this is distinct from regenerating the six document embeddings.

Query: **“How do I recover my account password?”**. Actual Qdrant results:

| Rank | Document ID | Similarity |
| --- | --- | --- |
| 1 | `it-password` | 0.75234854 |
| 2 | `it-vpn` | 0.63486370 |
| 3 | `db-backup` | 0.61184200 |

50.293 ms total; 16.507 ms Qdrant SDK; 16.066 ms document/query embedding; 17.489 ms initial compatibility probe. [Full captured response](phase-4.3-search.json).

Query: **“How do I save a copy of the MariaDB database?”**, with department `Database` AND category
`administration`:

| Rank | Document ID | Similarity |
| --- | --- | --- |
| 1 | `db-backup` | 0.78425646 |
| 2 | `db-performance` | 0.64769350 |

55.327 ms total; 17.705 ms Qdrant SDK; 19.040 ms document/query embedding; 18.312 ms initial compatibility probe. [Full captured response](phase-4.3-filtered-search.json).

Qdrant performed cosine scoring, filtering and ranking. Python submitted the query
vector and formatted the returned hits; no all-vector download or Python scoring
was used. These scores describe this small corpus/model run, not a quality
benchmark or probabilities. Durations are actual monotonic measurements and vary.

## Restart persistence

1. The native Qdrant process PID **120570** was gracefully terminated with
   SIGTERM and exited successfully. It was restarted as PID **121793** using
   the same configuration and `qdrant/storage/` files.
2. A fresh standalone Python process found **6** points after that restart.
   [Inspection](phase-4.3-after-restart.json), [embedding reuse](phase-4.3-after-restart-reuse.json)
   and [search](phase-4.3-after-restart-search.json) were captured separately.
3. FastAPI PID **122131** was then stopped and restarted as PID
   **123989**. The new application still found **6** points; reindexing
   reused **6** embeddings, generated **0** document embeddings, and all six stored
   content hashes matched the original indexing capture.
4. The password query still ranked `it-password` first with similarity
   **0.75234854** after both restarts.

[Machine-readable persistence checks](phase-4.3-persistence.json) include
post-restart responses, actual metrics and process IDs. This proves native
server and Python application persistence; no Docker container restart was tested.

## Live REST verification

[Actual API responses](phase-4.3-api.json) record HTTP status and bodies for:

- Collection information with six documents and three scroll pages of two.
- Insert, retrieve, metadata-only update (zero document embeddings), text update
  (one document embedding), filtered exact search and deletion.
- Missing-document GET and PUT returning 404 after deletion.
- Final count returning to six after removing the verification-only document.
- Preserved `/health`, Phase 4.1 embeddings (768 coordinates validated; vector
  omitted from the evidence file), and Phase 4.2 indexing/search through HTTP.

The API-only verification point scored **0.64351140** for “Forgot my password”
under its IT/verification filter, with **24.937 ms** total measured operation time.
It was deleted after verification. The six educational fixtures remain stored.

## Reproduce without Docker

From the project root, start native Qdrant in one terminal:

```bash
.tools/qdrant --config-path qdrant/config.yaml
```

Install the binary using the [README commands](../README.md#start-qdrant-directly-without-docker)
if needed. Start Ollama separately, then from `python-ai-service/`:

```bash
ollama pull nomic-embed-text
uv sync --locked
uv run python examples/qdrant_setup.py
uv run python examples/qdrant_index.py
uv run python examples/qdrant_index.py
uv run python examples/qdrant_search.py --query 'How do I recover my account password?'
uv run python examples/qdrant_filtered_search.py --query 'How do I save a copy of the MariaDB database?' --department Database --category administration
uv run python examples/qdrant_inspect.py --limit 2
uv run uvicorn ai_service.main:app --host 127.0.0.1 --port 8000
```

Stop/restart Qdrant using the same working directory and storage, and repeat
inspection/indexing/search in fresh Python processes. Do not delete the storage
folder. See [REST contracts](API.md) for CRUD and pagination.
