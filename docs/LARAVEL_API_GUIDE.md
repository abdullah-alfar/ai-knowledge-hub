# Phase 4.6 — Laravel API and local execution

All commands assume native MariaDB, Qdrant and Ollama. No Docker or Redis is
required. Laravel is the user-facing API; Python listens privately on localhost.
The earlier Python endpoints remain available for standalone lessons.

## 1. Install and configure

From the project root, install PHP 8.2+ and Composer, Python 3.12 and uv.
PHP needs PDO MySQL, mbstring, XML/DOM, curl, fileinfo, tokenizer and standard
Laravel extensions; zip supports DOCX tooling. The verified runtime used PHP 8.4.
Install dependencies:

```bash
cd laravel-backend
composer install
# First setup only: do not overwrite an existing configured .env.
cp -n .env.example .env
php artisan key:generate
cd ../python-ai-service
uv sync --dev
cp -n .env.example .env
cd ..
```

Native MariaDB must accept the requested local learning credentials `root/root`
over TCP. Connect interactively (enter `root` at the password prompt):

```bash
mariadb --host=127.0.0.1 --user=root --password
```

```sql
CREATE DATABASE IF NOT EXISTS ai_knowledge_hub CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE DATABASE IF NOT EXISTS ai_knowledge_hub_test CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

If root currently uses socket authentication, a MariaDB administrator must enable
password authentication for the local account before the TCP command works.
Laravel's `.env` uses:

```dotenv
APP_ENV=local
APP_DEBUG=false
APP_URL=http://127.0.0.1:8002
DB_CONNECTION=mysql
DB_HOST=127.0.0.1
DB_PORT=3306
DB_DATABASE=ai_knowledge_hub
DB_USERNAME=root
DB_PASSWORD=root
QUEUE_CONNECTION=database
CACHE_STORE=database
AI_SERVICE_URL=http://127.0.0.1:8001
AI_SERVICE_TIMEOUT=240
AI_SERVICE_INDEX_TIMEOUT=600
AI_JOB_TIMEOUT=900
AI_JOB_ATTEMPTS=3
AI_JOB_BACKOFF=10,30,60
DB_QUEUE_RETRY_AFTER=960
DOCUMENT_MAX_UPLOAD_KB=9765
```

Generate one secret with `openssl rand -hex 32` and put the same value in
`AI_SERVICE_API_KEY` in **both** `.env` files. Do not commit it or send it to
user-facing clients. Set Python `APP_ENVIRONMENT=local`, retain the existing native
Qdrant URL/collection settings, and keep `OLLAMA_NUM_GPU=0` for CPU execution.
Python staging/production require a key; only explicit local/test configuration
allows it to be absent for earlier standalone lessons. A configured key is
mandatory on every protected HTTP call, even in local mode. `/health` is public.
Changes require restarting Python and queue workers; run `php artisan config:clear`
after Laravel configuration changes.

Use the existing Qdrant instance on `127.0.0.1:6333`; do not recreate its collections.
Ensure native Ollama is running, then install the models if missing:

```bash
ollama pull nomic-embed-text
ollama pull qwen2.5:3b
cd laravel-backend
php artisan migrate --seed
```

Default seeding is deliberately empty. For an optional real fixture user, set
`DEMO_USER_EMAIL` and a `DEMO_USER_PASSWORD` of at least 12 characters in Laravel's
local `.env`, then run `php artisan db:seed`. To seed documents, conversations,
messages and sources through real operations, also set `DEMO_SEED_WORKFLOW=true`:

```bash
php artisan db:seed
# With Python running, index the queued sample PDF:
php artisan queue:work database --stop-when-empty --timeout=900
# With Ollama running, generate and persist a real answer and source snapshot:
php artisan db:seed
```

The first seed queues `policies.pdf` and creates a conversation. The second uses
that indexed document to ask a real question. No artificial answers, vectors or
metrics are inserted by seeders. Repeated seeding keeps existing user passwords
and existing conversation messages. These fixture seeders run only in local mode.

## 2. Start three processes

From the project root, in separate terminals:

```bash
cd python-ai-service
uv run uvicorn ai_service.main:app --host 127.0.0.1 --port 8001
```

```bash
cd laravel-backend
php artisan serve --host=127.0.0.1 --port=8002
```

```bash
cd laravel-backend
php artisan queue:work database --sleep=1 --timeout=900
```

The application upload limit is 9,765 KiB; PHP's upload/post limits must be higher
to accept files up to that size. The small sample PDF fits PHP's usual defaults.
Inspect the CLI configuration with `php --ini` and set `upload_max_filesize=12M`
and `post_max_size=13M` in that ini file, then restart the server. Alternatively,
replace the Laravel serve process with this command from the project root:

```bash
cd laravel-backend/public
php -d upload_max_filesize=12M -d post_max_size=13M -S 127.0.0.1:8002 ../vendor/laravel/framework/src/Illuminate/Foundation/resources/server.php
```

Passing `-d` to `artisan serve` itself does not propagate those options to its
child PHP server. Python's 10,000,000-byte limit is also enforced. The defaults satisfy
`index HTTP timeout (600s) < job timeout (900s) < queue retry_after (960s)`.
Configuration validates this ordering. If changing these settings, change the
worker's `--timeout` consistently too. Database job attempts/backoff come from the
AI job configuration; no Redis lock or queue is used.

## 3. Authenticate and upload

The following commands run from the project root and use `jq` to read JSON.
Choose a unique registration email. Registration returns a Sanctum token:

```bash
API=http://127.0.0.1:8002/api
TOKEN=$(curl --fail-with-body -s "$API/register" \
  -H 'Accept: application/json' -H 'Content-Type: application/json' \
  -d '{"name":"Policy Learner","email":"learner@example.test","password":"LocalLearning123!","password_confirmation":"LocalLearning123!"}' | jq -r '.token')
curl --fail-with-body -s "$API/me" -H "Authorization: Bearer $TOKEN" -H 'Accept: application/json'
```

For an existing account, replace registration with:

```bash
TOKEN=$(curl --fail-with-body -s "$API/login" \
  -H 'Accept: application/json' -H 'Content-Type: application/json' \
  -d '{"email":"learner@example.test","password":"LocalLearning123!"}' | jq -r '.token')
```

Upload the real sample PDF (or replace the path with your own PDF/DOCX/TXT/Markdown):

```bash
DOCUMENT_ID=$(curl --fail-with-body -s "$API/documents" \
  -H "Authorization: Bearer $TOKEN" -H 'Accept: application/json' \
  -F 'file=@python-ai-service/examples/samples/policies.pdf' | jq -r '.data.id')
curl --fail-with-body -s "$API/documents/$DOCUMENT_ID" \
  -H "Authorization: Bearer $TOKEN" -H 'Accept: application/json' | jq
```

Upload returns HTTP 202 with `pending`. The worker moves through `processing` to
`indexed` or `failed`. Poll the details endpoint until indexed before asking.
Extraction errors, scanned PDFs and corrupted content can fail asynchronously;
the API's extension/MIME checks do not replace Python's extraction validation.
Private originals are stored under `storage/app/private/documents/<user>/<uuid>`
with their extension. They are served only after an ownership check; no public
storage symlink is required. Internal paths are omitted from API resources.

```bash
curl --fail-with-body -s "$API/documents?page=1" \
  -H "Authorization: Bearer $TOKEN" -H 'Accept: application/json' | jq
curl --fail-with-body "$API/documents/$DOCUMENT_ID/download" \
  -H "Authorization: Bearer $TOKEN" -H 'Accept: application/json' -o /tmp/downloaded-policy.pdf
# After fixing an indexing failure:
curl --fail-with-body -s -X POST "$API/documents/$DOCUMENT_ID/retry" \
  -H "Authorization: Bearer $TOKEN" -H 'Accept: application/json' | jq
```

Retry accepts pending/failed documents and rejects incompatible states with 409.

## 4. Ask a question and inspect history

```bash
CONVERSATION_ID=$(curl --fail-with-body -s "$API/conversations" \
  -H "Authorization: Bearer $TOKEN" -H 'Accept: application/json' \
  -H 'Content-Type: application/json' -d '{"title":"HR policy questions"}' | jq -r '.data.id')
curl --fail-with-body -s "$API/conversations/$CONVERSATION_ID/preview" \
  -H "Authorization: Bearer $TOKEN" -H 'Accept: application/json' \
  -H 'Content-Type: application/json' \
  -d '{"question":"How many vacation days do employees receive?","top_k":3,"min_similarity":0.7}' | jq
curl --fail-with-body -s "$API/conversations/$CONVERSATION_ID/ask" \
  -H "Authorization: Bearer $TOKEN" -H 'Accept: application/json' \
  -H 'Content-Type: application/json' \
  -d '{"question":"How many vacation days do employees receive?","top_k":3,"min_similarity":0.7}' | jq
curl --fail-with-body -s "$API/conversations/$CONVERSATION_ID/messages?page=1" \
  -H "Authorization: Bearer $TOKEN" -H 'Accept: application/json' | jq
curl --fail-with-body -s "$API/conversations" \
  -H "Authorization: Bearer $TOKEN" -H 'Accept: application/json' | jq
```

Preview retrieves context and shows the actual prompt without generating an answer
or creating messages. Ask is synchronous and saves a question plus an assistant
message. HTTP 200 can contain assistant status `answered`, `insufficient_context`
or `failed`; inspect that field. Metrics are actual provider timings/usage or null
when no AI operation ran. Source snapshots include original text, page and score.
Questions are limited to 4,000 characters; `top_k` is 1–64 and `min_similarity` is
−1 to 1. Optional `max_context_tokens` is 1–32,768. `filters` can contain only
`department` and `category` string values. The current upload API supplies owner
metadata, not department/category input; these filters are useful only when the
indexed payload actually has matching metadata.

Clients cannot supply document allowlists or chat messages. Laravel derives the
allowlist from owned, indexed records, with an explicit 1,000-document limit.
No owned indexed documents means no Python request. Python independently treats
an empty allowlist as no results. Returned source ownership is checked before
persistence. Existing conversation history is never forwarded to the LLM.

## 5. Delete and retry safely

```bash
curl --fail-with-body -s -X DELETE "$API/documents/$DOCUMENT_ID" \
  -H "Authorization: Bearer $TOKEN" -H 'Accept: application/json' | jq
# Worker removes chunks and private original, then removes the MariaDB document row.
# The document details endpoint subsequently returns 404.
curl --fail-with-body -s "$API/conversations/$CONVERSATION_ID/messages" \
  -H "Authorization: Bearer $TOKEN" -H 'Accept: application/json' | jq
# This explicitly deletes the conversation and its messages/source snapshots:
curl --fail-with-body -X DELETE "$API/conversations/$CONVERSATION_ID" \
  -H "Authorization: Bearer $TOKEN" -H 'Accept: application/json'
curl --fail-with-body -X POST "$API/logout" \
  -H "Authorization: Bearer $TOKEN" -H 'Accept: application/json'
```

Deletion returns 202 (`deleting`), not immediate success. Python 404 is an
idempotent cleanup success. Remote errors retain the original and record; exhausted
attempts mark `delete_failed`. Send DELETE again after fixing the service. Indexing
and deletion share a per-document MariaDB advisory lock. Index jobs do not reset a
record that is already deleting or indexed. Sanitized errors omit provider bodies,
URLs and credentials.

MariaDB and Qdrant are separate systems; there is no cross-service transaction.
A remote request may finish after a client timeout. Deterministic UUIDs, chunk
upserts, retained failure records and retries support recovery. A worker killed
mid-job may leave `processing` until its reserved queue job is retried; inspect
`php artisan queue:failed` and the record before manual recovery. These local
workers still need process supervision for unattended operation.

## API reference

Every route below is prefixed `/api`. Except register/login, all require a Sanctum
Bearer token and `Accept: application/json`. Lists are scoped to the current user.
Another user's document/conversation returns 403; missing records return 404.

| Method | Path | Success |
| --- | --- | --- |
| POST | `/register`, `/login` | 201 register / 200 login, user and token |
| GET | `/me` | 200 user |
| POST | `/logout` | 204, revoke current token |
| POST | `/documents` | 202, queued upload |
| GET | `/documents`, `/documents/{uuid}` | 200, list/details |
| GET | `/documents/{uuid}/download` | 200, private original |
| POST | `/documents/{uuid}/retry` | 202 |
| DELETE | `/documents/{uuid}` | 202, queued deletion |
| POST | `/conversations` | 201 |
| GET | `/conversations` | 200, paginated list |
| GET | `/conversations/{id}/messages` | 200, paginated history/sources |
| POST | `/conversations/{id}/ask` | 200, saved assistant response |
| POST | `/conversations/{id}/preview` | 200, context/prompt; service failures 502 |
| DELETE | `/conversations/{id}` | 204 |

Document/conversation pages contain 20 records; message pages contain 50. Invalid
input returns 422, oversized requests can be rejected by PHP before Laravel,
invalid/missing tokens return 401, login/register throttling returns 429.

## What to study

- `app/Services/AiServiceClient.php`: real endpoint schemas, HTTP timeouts,
  multipart streaming, Bearer authentication and response validation.
- `DocumentService.php`, `Jobs/DocumentJob.php`, `IndexDocumentJob.php`,
  `DeleteDocumentJob.php`: after-commit dispatch, state transitions, advisory locks
  and partial failure recovery.
- `ChatService.php`: server-derived ownership constraints and message/source writes.
- `Policies/`, `Http/Requests/`, `Http/Resources/`: authorization, validation,
  and safe API output. `routes/api.php` lists every application endpoint.
- `database/migrations/2026_12_03_000001_create_knowledge_tables.php`: users own
  documents/conversations; conversations own messages; messages own sources.
  Sources deliberately have no document foreign key, preserving historical text
  after a document is removed. No embedding columns exist in MariaDB.
- Python `ai_service/main.py` and `config.py`: constant-time shared-key validation
  and fail-closed staging/production settings.
- Python `rag_schemas.py`, `rag_service.py`, `qdrant_schemas.py`, `qdrant_store.py`:
  allowed-document filters passed to Qdrant, including empty-list semantics.
- Existing Python `processing.py`, `chunk_store.py`, `provider.py`,
  `llm_provider.py`: extraction, reusable embeddings and direct Ollama calls.

## Checks and real verification

Laravel tests use HTTP fakes and a real **separate** MariaDB database. They migrate
and drop test tables; the guard refuses any database name other than
`ai_knowledge_hub_test`. Create that database before running them.

```bash
cd laravel-backend
php artisan test
vendor/bin/pint --test
composer validate --strict
cd ../python-ai-service
uv run pytest -q
uv run ruff check .
uv run ruff format --check .
# Optional real Python tests require native Qdrant and Ollama:
RUN_QDRANT_INTEGRATION=1 RUN_RAG_INTEGRATION=1 uv run pytest -q
```

With Laravel, Python and native services running, from the project root:

```bash
uv run --project python-ai-service python python-ai-service/scripts/verify_laravel.py --laravel-url http://127.0.0.1:8002
```

This creates two real users, indexes a real PDF, runs queue jobs, asks a real
question, checks isolation, deletes its document, and verifies retained history.
It compares every pre-existing Qdrant collection's payload/vector hash before and
after. It logs out its tokens and writes `docs/phase-4.6-verification.json`; it keeps
its users and conversation history in MariaDB. It does not reset existing data.
If interrupted, inspect its last recorded document UUID and clean up only that
verification document through its owner account. See the
[recorded verification](PHASE_4_6_VERIFICATION.md) for actual results and limits.

## Phase 4.6.1 dashboard additions

The [dashboard guide](PHASE_4_6_1_VERIFICATION.md) uses Laravel port 8003 and Python
port 8002. Existing API-only port choices above remain valid when configured
consistently. Existing response wrappers and routes are preserved.

All routes below require the user's Sanctum Bearer token:

| Endpoint | Behavior |
| --- | --- |
| `GET /api/dashboard?from=2026-12-01&to=2026-12-03` | Owned document/status/chunk counts, conversations, question outcomes, measured latency/token/similarity aggregates and daily activity |
| `GET /api/settings` | Allowlisted model names, dimensions, RAG defaults and service availability; no credentials or internal URLs |
| `GET /api/documents?search=policy&status=indexed&page=1` | Owned filename search, validated lifecycle status and existing 20-item pagination |

Date filters are inclusive `YYYY-MM-DD` message dates. Document/conversation totals
are current totals; message-derived metrics/activity/outcomes use the range.
Missing measurements remain JSON null. Similarities are from saved cited sources,
not every retrieved candidate. Daily values are grouped using persisted server dates.

Existing `POST /api/conversations/{id}/ask` and `/preview` additionally accept:

```json
{
  "question": "What is the vacation policy?",
  "selected_document_ids": ["<owned-indexed-document-uuid>"],
  "top_k": 5,
  "min_similarity": 0.7,
  "max_context_tokens": 2000,
  "temperature": 0.1,
  "top_p": 0.9,
  "max_output_tokens": 500
}
```

Omit `selected_document_ids` to search all owned indexed documents; an empty array
searches none and never calls Python. Non-owned/non-indexed IDs return 422. Laravel
forwards its verified allowlist as `document_ids` and validates returned sources.
Top-k: 1–64, similarity: -1–1, max context: 1–32768, temperature: 0–2,
top-p: greater than 0 through 1, max output: 1–32767. Python additionally validates
output reservation against the configured context window. Overrides apply to one
request; server defaults are unchanged. Preview does not save messages or call
the generation model (the dashboard can create an empty playground conversation).

Ask keeps the existing HTTP 200 message contract: check `data.status`. Provider
failures persist a sanitized assistant message with `status: failed` and null
metrics. Preview failures use an HTTP error; unavailable Settings return 503.
The additive `documents.indexing_ms` response is measured elapsed time around the
successful Python indexing HTTP request, excluding queue wait. Historical records
remain null; timestamps are not presented as durations.

The dashboard uses a same-origin `/api` proxy with the existing Bearer-token
Sanctum implementation. It does not enable wildcard credentialed CORS or use
cookie-based stateful SPA authentication. Use a same-origin Laravel reverse proxy
and SPA history fallback when serving `frontend/dist` outside Vite; `pnpm build`
alone does not provide an API proxy.

## Phase 4.7.1 retrieval controls

Both conversation `/preview` and `/ask` accept the following additional validated
fields, forwarded to Python without implementing retrieval in PHP:

```json
{
  "question": "What does NDMO-DQ-007 require for employee_records?",
  "retrieval_strategy": "hybrid",
  "candidate_top_k": 20,
  "final_top_k": 5,
  "min_similarity": 0.7,
  "bm25_k1": 1.5,
  "bm25_b": 0.75,
  "rrf_k": 60,
  "reranking_enabled": false
}
```

Strategy is `semantic` (default), `bm25`, or `hybrid`. Candidate/final limits are
integers 1–64; candidate must accommodate the final limit. `final_top_k` overrides
legacy `top_k`. BM25 k1 is greater than 0 through 10, b is 0–1, and RRF k is an
integer 1–10000. Cosine thresholds apply only to the semantic branch. Optional
`selected_document_ids` and existing metadata filters work across all strategies.

Laravel checks ownership of both final sources and every returned preview stage.
Preview exposes semantic, BM25, RRF, reranking and final results via
`retrieval_stages`; it does not create messages or generate an answer. Ask saves
the actual retrieval strategy and available timing/count metrics with the
conversation response. A BM25-only cited source stores null cosine similarity;
analytics averages measured numeric similarities only. Missing metrics remain
null, including preview generation time and unused retrieval stages.

Apply `php artisan migrate` before using BM25-only answers: the additive migration
allows null source similarity without removing existing records. Install the
optional Python reranking dependencies before enabling that control. See the
[Python contract](API.md#phase-471--advanced-retrieval) for score/metric semantics
and [verification evidence](PHASE_4_7_1_VERIFICATION.md) for real CPU results.
