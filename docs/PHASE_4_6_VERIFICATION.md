# Phase 4.6 — verification evidence

Executed on **3 December 2026**, starting 09:56:37 UTC (12:56:37 Asia/Amman).
The [raw workflow report](phase-4.6-verification.json) contains actual API responses,
Qdrant payloads, timings and queue worker output. A separate
[MariaDB inspection](phase-4.6-mariadb-inspection.json) records final database state.
No credentials or user tokens are included.

## Automated checks

| Check | Result |
| --- | --- |
| Laravel `php artisan test` | 21 tests passed, 107 assertions |
| `vendor/bin/pint --test` | Passed |
| `composer validate --strict` | Valid |
| Python `RUN_QDRANT_INTEGRATION=1 RUN_RAG_INTEGRATION=1 uv run pytest -q` | 260 passed, including all three opt-in live tests |
| `uv run ruff check .` | Passed |
| `uv run ruff format --check .` | 59 files already formatted |

Laravel service integration tests use **HTTP fakes**, temporary private storage
and the separate real MariaDB database `ai_knowledge_hub_test`. They do not prove
LLM answer quality. They cover authentication, owner checks, validation, queue
dispatch, indexing failures/retries/idempotency, advisory lock contention using a
second MariaDB connection, deletion, source persistence, connection/response
failures, constrained retrieval, empty authorization sets and preview isolation.
Python unit tests use controlled test doubles; three explicitly enabled tests
use native Qdrant and Ollama. All earlier Python tests are retained.

The Python run emitted two dependency warnings: Starlette's deprecated HTTPX test
client integration and Qdrant local exact-mode ignoring search parameters. They
were warnings, not failures. Mock vectors and responses exist only in tests.

## Real end-to-end workflow

Runtime: Laravel 12.75, PHP 8.4.28, MariaDB 10.11.20, native Qdrant and native
Ollama, CPU inference (`OLLAMA_NUM_GPU=0`). Python and Laravel were bound to
127.0.0.1 ports 8001 and 8002 respectively. No Docker or Redis was required.

1. Registered two separate users through Laravel (IDs 1 and 2).
2. Uploaded the actual four-page `examples/samples/policies.pdf` (2,302 bytes)
   through the authenticated Laravel API. The private file was assigned document
   UUID `1354df11-7b2c-4d30-9b49-0beb91013ad0`.
3. Laravel returned `pending`; a real MariaDB queue worker indexed it in
   **719.58 ms**. The document became `indexed` with **4 chunks**.
4. Qdrant inspection found exactly four points for that UUID, all with
   **768-dimensional nomic-embed-text embeddings**, original PDF text/page
   metadata and `owner_user_id: "1"`. Embeddings remain in Qdrant, not MariaDB.
5. Created conversation 1, previewed the prompt, then asked through Laravel:
   **“How many vacation days do employees receive?”**
6. Actual `qwen2.5:3b` response:

   > Employees receive twenty paid vacation days per year. [1]

   Status: `answered`; prompt version: `grounded-policy-qa@1.0.2`.
   Source [1]: `policies.pdf`, page **2**, similarity **0.8605713**,
   chunk `30c418fe-c103-5723-95d0-f6071aea1921`.

| Actual ask metric | Value |
| --- | ---: |
| Query embedding | 19.576486 ms |
| Qdrant retrieval | 8.306386 ms |
| Generation | 9,585.326270 ms |
| Python RAG execution | 9,614.755737 ms |
| Ollama input tokens | 455 |
| Ollama output tokens | 24 |
| Retrieved / selected chunks | 1 / 1 |

These are measured provider/RAG timings, not total browser latency or a benchmark.
The initial model load is included in generation. Preview had its own actual
28.250660 ms execution and performed no generation. Reruns can produce different
answers and timings.

## Isolation and deletion

- Direct Python `/rag/ask` without the configured internal key returned **401**.
- User 2 received **403** for user 1's document view, download, retry, delete and
  conversation history. User 2's document list contained **0** documents.
- User 2 asking the same question received `insufficient_context`, no sources,
  and null metrics/model. Laravel did not make an unrestricted Python request.
  Automated tests additionally assert that no outbound HTTP request occurs.
- Owner DELETE returned `deleting`. A real delete queue job completed in
  **73.25 ms**. Afterwards the document endpoint returned **404** and Qdrant held
  **0** chunks for the new UUID.
- Direct MariaDB inspection confirmed **0** remaining document rows for that
  UUID, **0** queued jobs, **0** failed jobs, and no private original file.
- Conversation 1 still contains its **2 messages** and **1 source snapshot**.
  Assistant message 2 retains the answer, model, prompt version and actual metrics;
  its source retains page 2, original text and score. The document ID deliberately
  has no source-table foreign key, so document removal cannot erase this history.
- Both temporary API tokens were logged out. The verification users/conversations
  remain in MariaDB for inspection; the verification PDF has been removed.

## Existing Qdrant data preservation

The script scrolls each collection with payloads and vectors, sorts by point ID,
serializes canonically and computes SHA-256 before upload and after cleanup.
Every pre-existing collection's point count and content hash matched:

| Collection | Points before / after | SHA-256 of payloads and vectors |
| --- | --- | --- |
| `ai_knowledge_hub` | 6 / 6 | `7976d210f30172b0b38eaf70a7f45c576c72cf20c73b5284c4aa277628745b89` |
| `ai_knowledge_hub_chunks` | 4 / 4 | `dc97015c4595abd665d3b853cc45ca0ab7ea6b4d7daeef21d0785d4b968ac847` |
| `star_charts` | 5 / 5 | `561240f81f7960611535c226bdb1e8c83cf036f06da4446eca8f77a195310cc5` |

No existing collection was deleted or recreated. The new document reused the
existing compatible chunk collection and only its own UUID's chunks were deleted.

## Reproduce and inspect

Follow [the setup and complete cURL guide](LARAVEL_API_GUIDE.md), then run from
the project root with native services and both APIs running:

```bash
uv run --project python-ai-service python python-ai-service/scripts/verify_laravel.py --laravel-url http://127.0.0.1:8002
```

This creates fresh accounts/history, processes queue jobs and overwrites the JSON
workflow report with new measured results. It does not reset databases. For direct
inspection, connect using `mariadb -h 127.0.0.1 -u root -p ai_knowledge_hub` and run:

```sql
SELECT id, user_id, status, total_chunks FROM documents;
SELECT id, conversation_id, role, status, model, prompt_version FROM messages;
SELECT message_id, source_id, document_id, filename, page_number, similarity FROM message_sources;
SELECT COUNT(*) AS queued FROM jobs;
SELECT COUNT(*) AS failed FROM failed_jobs;
```

## Limits

This verifies one small PDF workflow and explicit two-user checks, not production
load or adversarial security coverage. Asking is synchronous and CPU generation
can be slow; HTTP/job/queue timeouts must remain consistent. There is no atomic
transaction spanning MariaDB, HTTP and Qdrant: failures retain retryable records,
but a remote request can finish after timeout. Worker supervision and operational
recovery remain necessary. Retrieval supports at most 1,000 owned indexed document
IDs per question and reports an explicit error beyond that limit.

The internal key protects AI HTTP endpoints but does not provide user-level
identity inside Python; Laravel owns user authorization and must remain the public
entry point. Local/test standalone Python mode may explicitly omit the key;
staging/production fail startup without it. Advanced tenancy/RBAC remains Phase
4.10. Citation checks validate structure and source membership; they cannot prove
every generated factual claim is entailed. No conversation history is sent to the
LLM, and no Phase 4.7+ functionality has been implemented.
