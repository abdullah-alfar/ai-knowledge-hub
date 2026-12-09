# Phase 4.6.1 — Dashboard setup and verification

Verified on 3 December 2026 using native MariaDB, Qdrant and CPU Ollama. This phase adds a React dashboard and minimal API integration; phases 4.7–4.10 remain planned.

## Architecture and project structure

```text
Browser :5173 → Vite /api proxy → Laravel :8003
                                  ├── MariaDB :3306 / database queue
                                  └── private Python :8002 → Qdrant :6333 / Ollama :11434
frontend/
  src/pages/              Overview, Documents, Chat/Conversations, Playground, Analytics, Settings, Auth
  src/components/         source inspection, document selection, Shadcn components
  src/api.ts              authenticated Laravel requests and upload progress
  tests/                  real browser workflow and outage tests
laravel-backend/           existing API plus owned dashboard statistics and safe settings
python-ai-service/        existing AI logic plus protected read-only dashboard configuration
```

The browser exclusively calls Laravel through relative `/api` URLs. Its Sanctum bearer token is held in sessionStorage and cleared on logout or a 401 response; it is separate from the private shared service secret. Vite's development proxy keeps browser requests same-origin, so no permissive CORS change is required. For deployment, serve the built frontend with a same-origin reverse proxy for `/api` to Laravel; Vite's proxy is development-only. Python's internal endpoints remain protected by the existing API key. Neither infrastructure credentials nor internal service URLs are returned by Settings.

## Install and configure

Use Python 3.12/uv, PHP 8.2+ with Composer and the existing Laravel extensions, Node 22.12+ and pnpm 10. Native Qdrant is already installed in this workspace; see the earlier README native installation instructions for another machine. No Docker or Redis is required.

From the repository root, install dependencies:

```bash
cd python-ai-service
uv sync --dev
```

```bash
cd laravel-backend
composer install
```

```bash
cd frontend
pnpm install --frozen-lockfile
```

Copy each `.env.example` to `.env` **only if the corresponding `.env` does not already exist**. Preserve existing secrets, database names and collection names. Generate a shared secret with `openssl rand -hex 32`, then put the same value in both backends. Never put this secret in frontend environment variables.

Python `.env` settings for this dashboard port arrangement:

```dotenv
APP_ENVIRONMENT=local
AI_SERVICE_API_KEY=<same-random-shared-secret>
OLLAMA_BASE_URL=http://127.0.0.1:11434
OLLAMA_NUM_GPU=0
EMBEDDING_MODEL=nomic-embed-text
GENERATION_MODEL=qwen2.5:3b
QDRANT_URL=http://127.0.0.1:6333
QDRANT_COLLECTION=ai_knowledge_hub
QDRANT_CHUNK_COLLECTION=ai_knowledge_hub_chunks
```

Laravel `.env`:

```dotenv
APP_URL=http://127.0.0.1:8003
APP_DEBUG=false
DB_CONNECTION=mysql
DB_HOST=127.0.0.1
DB_PORT=3306
DB_DATABASE=ai_knowledge_hub
DB_USERNAME=root
DB_PASSWORD=root
QUEUE_CONNECTION=database
AI_SERVICE_URL=http://127.0.0.1:8002
AI_SERVICE_API_KEY=<same-random-shared-secret>
AI_SERVICE_TIMEOUT=240
AI_SERVICE_INDEX_TIMEOUT=600
DB_QUEUE_RETRY_AFTER=960
```

Frontend `.env` contains only the server-side proxy target:

```dotenv
LARAVEL_API_URL=http://127.0.0.1:8003
```

The older Phase 4.6 examples use a different Laravel/Python port pair. Override those example values consistently as shown above. Restart the queue worker after changing Laravel environment values. If Laravel configuration was cached, run `php artisan config:clear`.

For a new installation, create the application database using the MariaDB setup in [the Laravel guide](LARAVEL_API_GUIDE.md). From `laravel-backend`, generate the application key **only on a new installation with an empty APP_KEY**, then apply additive migrations:

```bash
php artisan key:generate
php artisan migrate
```

For an existing installation, run only `php artisan migrate`. Never run `migrate:fresh` or reset the existing database. The new nullable `documents.indexing_ms` column preserves historical records; unknown historical durations remain unavailable.

Install models once:

```bash
ollama pull nomic-embed-text
ollama pull qwen2.5:3b
```

## Start services

Run each block in a separate terminal from the repository root. Skip services already listening on their ports. In particular, an existing native Qdrant on 6333 should be reused.

```bash
sudo systemctl start mariadb
```

```bash
.tools/qdrant --config-path qdrant/config.yaml
```

```bash
ollama serve
```

```bash
cd python-ai-service
uv run uvicorn ai_service.main:app --host 127.0.0.1 --port 8002
```

```bash
cd laravel-backend
php artisan serve --host=127.0.0.1 --port=8003
```

```bash
cd laravel-backend
php artisan queue:work database --sleep=1 --timeout=900
```

```bash
cd frontend
pnpm dev
```

Open **http://127.0.0.1:5173**. Laravel is at 8003 and Python at 8002, but browser code uses neither Python nor Qdrant directly. Native Qdrant persists data in the existing configured storage directory. Database queue jobs require the worker above; pending documents cannot complete without it.

## Dashboard walkthrough

1. Register an account or sign in. Overview starts with actual owned counts and explicit empty states.
2. Open Documents. Drop a PDF, DOCX, TXT or Markdown file, or use the file picker. Watch upload progress and automatic indexing status refresh. Search by filename, filter status, and inspect details, original download, chunk count and measured indexing duration. Failed jobs expose their reason and a retry action.
3. For a simple reproducible example, save this fictional policy as `cedar-policy.txt` and upload it:

   ```text
   Fictional Cedar HR policy. All full-time employees receive 24 paid vacation days each calendar year. Vacation requests must be submitted to HR at least 10 working days before the planned leave. IT support can reset passwords through the internal help desk. Database administrators perform encrypted MariaDB backups every night.
   ```

4. Wait for **Indexed**, open AI Chat, select the document, and ask: `How many paid vacation days do full-time employees receive each year?` A source reference below the answer opens a sheet with filename, page where available, source/chunk IDs, source text, similarity and available metadata. Copy the answer or reload the conversation to verify persistence.
5. Conversations lists saved threads. A new conversation starts a fresh thread; previous messages are stored for display but are not sent as conversational memory to the model.
6. Open RAG Playground. Enter a question and adjust supported retrieval/context/generation controls. **Preview RAG Prompt** embeds and retrieves but never invokes generation or saves chat messages. Inspect all eight tabs, including selected/excluded context, prompts, sources and token budget. **Generate Answer** invokes the generation model and persists the result through Laravel.
7. Open AI Analytics and optionally select an inclusive date range. Metrics and question outcomes come from owned saved messages; document counts represent the current library. Settings shows safe read-only configuration and live service availability.
8. Delete the document after confirmation. The worker deletes its Qdrant chunks and original file; saved conversations retain their authorized source snapshots. Sign out to end the browser session.

## API integration and measurement boundaries

New authenticated routes are `GET /api/dashboard` (optional `from`/`to`) and `GET /api/settings`. Existing document and conversation routes remain compatible. Ask/preview requests accept validated `selected_document_ids`, temperature, top_p and max_output_tokens alongside existing retrieval controls. Laravel derives the allowed document set and checks returned source ownership; browser-supplied IDs cannot grant access. An explicitly empty selection does not fall back to all documents.

The protected Python `/internal/dashboard` reads configuration and service availability without creating collections, embedding text or generating an answer. Its response is allowlisted before reaching the browser.

Indexing duration measures the successful Python indexing HTTP call using a monotonic clock; it excludes queue wait. RAG embedding, retrieval, generation and total durations are actual execution measurements. Provider-reported input/output tokens are separate from conservative UTF-8 prompt-budget estimates. Missing historical values and unavailable pipeline steps are labeled unavailable. Preview has no generation object and no actual generation token counts; its zero generation duration means the step was skipped. Context building, prompt building and validation do not have separate backend timing instrumentation, so the dashboard does not invent durations for them.

## Automated checks

All earlier tests were preserved. Final results:

| Check | Result |
|---|---|
| Python suite including existing real Qdrant/RAG integrations | **263 passed** |
| Ruff lint and formatting | Passed |
| Laravel suite on separate test database | **25 passed, 147 assertions** |
| Laravel Pint / Composer validation | Passed |
| Frontend TypeScript / ESLint | Passed |
| Frontend unit/component tests | **6 passed** |
| Native browser workflow | **1 passed**, final run 15.7 s |
| Python outage browser scenario | **1 passed** |
| Ollama outage browser scenario | **1 passed** |
| Production frontend build | Passed |

Commands from the relevant subdirectories:

```bash
# python-ai-service
RUN_QDRANT_INTEGRATION=1 RUN_RAG_INTEGRATION=1 uv run pytest -q
uv run ruff check .
uv run ruff format --check .
```

```bash
# laravel-backend; phpunit.xml uses the separate ai_knowledge_hub_test database
php artisan test
vendor/bin/pint --test
composer validate
```

```bash
# frontend; browser tests require the running native stack and the Chromium installation
pnpm exec playwright install chromium
pnpm run typecheck
pnpm run lint
pnpm test
pnpm run build
pnpm exec playwright test tests/dashboard.spec.ts
```

The browser workflow creates clearly named QA accounts, a fictional policy and conversations, then deletes its uploaded document. It uses real services, not request mocks. Backend/unit tests use controlled fixtures/mocks as appropriate and are separate from the native evidence below. Verification used an isolated database queue named `dashboard-qa` for the QA Laravel server and worker (`DB_QUEUE=dashboard-qa` and `--queue=dashboard-qa`) to avoid the already-running worker with a different Python URL consuming QA jobs.

Outage tests require an additional Laravel/Vite pair, for example Laravel 8004 and frontend 5174. For the Python scenario, start that Laravel process with `AI_SERVICE_URL=http://127.0.0.1:8006 AI_SERVICE_TIMEOUT=5` while nothing listens on 8006. For Ollama, start another Python on 8005 with `OLLAMA_BASE_URL=http://127.0.0.1:1`, the same shared key and existing Qdrant, then point the QA Laravel process at 8005. Restart the QA Laravel process when changing its environment. Start the QA frontend with `LARAVEL_API_URL=http://127.0.0.1:8004 pnpm dev --port 5174`. Then run, using an account with an indexed owned document:

```bash
DASHBOARD_URL=http://127.0.0.1:5174 DASHBOARD_FAILURE=python QA_EMAIL=<qa-email> pnpm exec playwright test tests/outages.spec.ts
DASHBOARD_URL=http://127.0.0.1:5174 DASHBOARD_FAILURE=ollama QA_EMAIL=<qa-email> pnpm exec playwright test tests/outages.spec.ts
```

The outage script uses the fixture password `LearningDashboard!2026`. Do not disrupt the normal services to run it. Default browser runs skip this scenario unless explicitly configured.

Non-blocking tool warnings: the build reports a Recharts chunk over 500 kB and upstream Zod annotation warnings. The Python suite reports two existing Starlette/Qdrant compatibility warnings. These did not fail validation.

## Actual native verification evidence

[Raw successful workflow](phase-4.6.1/native-evidence.json), [Python outage](phase-4.6.1/outage-python.json), [Ollama outage](phase-4.6.1/outage-ollama.json), and [preservation comparison](phase-4.6.1/preservation.json) record observed responses. Screenshots: [light](phase-4.6.1/overview-light.png), [dark](phase-4.6.1/overview-dark.png), [mobile](phase-4.6.1/overview-mobile.png).

Final workflow used `nomic-embed-text`, `qwen2.5:3b`, native Qdrant and MariaDB. Uploaded document `0c3ebb33-41e5-44b3-9618-62d7dc1ce389` was 327 bytes, produced **1 chunk with 768 dimensions**, and was deleted successfully afterward. Actual indexing duration was **81.557 ms**.

Question: “How many paid vacation days do full-time employees receive each year?”

Actual answer: “Full-time employees receive 24 paid vacation days each calendar year. [1]”

| Measurement | Observed value |
|---|---:|
| Source similarity | 0.8464189 |
| Embedding | 19.472 ms |
| Retrieval | 8.494 ms |
| Generation | 4389.020 ms |
| Total RAG execution | 4418.345 ms |
| Provider input / output tokens | 499 / 29 |
| Preview similarity | 0.8192258 |
| Preview execution | 36.061 ms |
| Preview saved messages | 0 |
| Cross-user document request | HTTP 403 |

At capture, this QA user's analytics showed 1 indexed document, 1 chunk, 2 conversations and 1 answered question. Browser API traffic used only `127.0.0.1:5173`. Reload retained the answer and citations. Mobile width 390 px had no horizontal overflow. Login, logout and expired-token redirect passed.

Both real outage tests displayed readable failed assistant messages with null execution/token measurements and no leaked internal URL, bearer token, key or traceback. The existing API returns HTTP 200 for a persisted message whose `status` is `failed`; this contract is preserved. Settings showed a readable error when Python was unreachable and an Unavailable indicator when Ollama was unreachable.

After QA document cleanup, all original Qdrant points, payloads and vectors compared exactly equal to the initial snapshots: `ai_knowledge_hub` **6**, `ai_knowledge_hub_chunks` **4**, `star_charts` **5**. Original Laravel users 1–2, conversations 1–2 and messages 1–4 remain present. QA accounts and clearly named conversations are retained as inspectable test history. No collections were deleted or recreated.

## Limits

No blocker remains for this phase. These are educational local-development services; CPU timings vary and the measurements above are observations, not performance guarantees. Historical documents lack indexing duration until successfully reindexed. Older persisted source snapshots may lack metadata; the panel labels that unavailable. No streaming, conversational model memory, reranking, hybrid search, evaluation framework, agents or Redis was added. Infrastructure configuration stays read-only.
