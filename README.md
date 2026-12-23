# AI Knowledge Hub

A standalone educational project for learning how Laravel and an independent
Python AI service power a RAG application. **Phases 4.1–4.9 are
implemented:** real Ollama embeddings, Python cosine similarity, in-memory semantic
search, persistent Qdrant retrieval, file extraction with chunk-level indexing,
grounded answer generation with source citations, and an authenticated Laravel API
backed by MariaDB and its database queue, plus a React learning dashboard, BM25/hybrid retrieval, optional CPU reranking, query optimization/compression, an offline evaluation benchmark, read-only function calling in chat and a bounded read-only agent. Qdrant runs directly without Docker.
Later phases remain planned.
The existing `ai-prompt-lab` project is separate and has not been modified.

## Phase 4.9 — AI agent

A separate **AI Agent** page (`/agent`) answers a question by calling one read-only tool at a
time. After each result, the model decides whether to call another tool or finish. AI Chat is
unchanged.

| Tool | Arguments | Returns |
| --- | --- | --- |
| `count_documents` | `status` (optional) | the count |
| `list_documents` | `status` (optional), `limit` 1–10 (default 5), newest first | ref, filename, status, upload date |
| `get_document_details` | `document_ref` | filename, status, upload date, chunk count, sanitized failure reason |
| `search_documents` | `query`, `document_ref` (optional) | the existing authorized RAG answer and sources |

The model never sees document UUIDs. It gets short references (`D1`, `D2`, …) that Laravel maps,
and a reference is valid only after a tool result in the same run returned it. The agent contract
is `contracts/agent_tools.json`, separate from the Phase 4.8 chat contract, and tests on both
sides assert it.

How it runs:
- **Laravel owns the loop** in a queued job (`RunAgentJob`, one attempt). Python's
  `POST /agent/step` is stateless: it returns one validated decision and never calls Laravel.
- **Before every step,** Laravel checks the limits: at most **5 steps and 120 seconds**.
- **Laravel re-validates every call.** It never executes an unknown tool, invalid arguments, an
  unknown reference or a repeated call. A repeated call ends the run.
- **Results are executed for the run's owner only,** and shortened to 3,000 characters before the
  model sees them.
- **A final answer needs a successful tool result,** and its numbers and filenames must appear in
  the question or the results. Otherwise, or when a limit is hit, the page shows a deterministic
  summary marked as not complete.
- **One active run per user.**
- **What the page shows:** previous runs and a polled step timeline (tool, arguments, result,
  duration). It does not show claimed model reasoning.

```bash
# laravel-backend
php artisan migrate        # adds agent_runs and agent_steps (new tables only)
# restart the Python service (serves /agent/step) and the queue worker (loads the new job)
# evaluation: 15 unreviewed cases, real model, isolated database and phase_4_9_* collection only
DB_DATABASE=ai_knowledge_hub_phase49 AI_SERVICE_URL=http://127.0.0.1:8012 php artisan agent:evaluate
```

Measured on CPU with `qwen2.5:3b`:
- Task success was **47 %** (7/15): 5/10 for one-step tasks and 2/5 for dependent two-step tasks.
- Runs averaged 2.73 steps, with a median of 11.7 s per run.
- The main failures: answering before using a tool, inventing `D1`, listing instead of searching,
  and announcing a next step inside a final answer.

See [traces, results and limitations](docs/PHASE_4_9_VERIFICATION.md).

### Files to study
- `laravel-backend/app/Services/Agent/AgentRunner.php`: the loop, limits, rejections, outcomes.
- `laravel-backend/app/Services/Agent/AgentTools.php`: allowlist, references, owner-scoped execution, truncation.
- `python-ai-service/ai_service/agent.py`: tool schemas, message building, validation of one model decision.

## Phase 4.8 — Function calling

AI Chat now also answers questions about your document **records** in MariaDB, not
only their contents. The model only *selects* a tool. Application code validates the
selection and executes it.

| Tool | Arguments | Executed by |
| --- | --- | --- |
| `count_documents` | `status` (optional) | Laravel, Eloquent, signed-in user only |
| `list_documents` | `status` (optional), `limit` 1–10 (default 5), newest first | Laravel, Eloquent, signed-in user only |
| `search_documents` | none; the original question is used | existing RAG flow, answer returned unchanged |

The flow: Laravel → Python `POST /tools/select` (native Ollama tool calling with
`qwen2.5:3b`, validated with Pydantic) → Laravel re-validates the selection against its
own allowlist and runs it for the Sanctum user → Python `POST /tools/answer` writes the
answer → Laravel checks that the answer contains the exact count or every filename.
Otherwise it uses a deterministic template. A missing, unknown or invalid selection is
never executed and falls back to the normal document search.

The rules shared by both sides are in `contracts/tools.json`, and tests in both
languages assert they match. Tool details (arguments, result snapshot, rejection reason,
fallback, latencies) are saved in `messages.tool_call` and shown in an expandable
**Tool** section under each chat answer.

```bash
# python-ai-service: restart the service so it serves /tools/*
uv run python examples/evaluate_tools.py          # 24 labeled cases, real model
# laravel-backend
php artisan migrate                               # adds messages.tool_call (nullable)
```

Tool routing is opt-in per request (`tool_routing: true`). The Chat page sends it,
while the RAG Playground and the other endpoints keep their RAG-only behavior. Measured
results: 54 % exact tool accuracy and 87.5 % after fallback on 24 unreviewed cases, with
about +1.5 s per question on CPU. See
[commands, results and limitations](docs/PHASE_4_8_VERIFICATION.md).

### Files to study
- `laravel-backend/app/Services/ChatService.php`: `route()` orchestrates and decides what runs.
- `laravel-backend/app/Services/Tools/DocumentTools.php`: allowlist, validation, user-scoped execution, verification.
- `python-ai-service/ai_service/tools.py`: tool schemas, native tool calling, answer verification.

## Phase 4.7.3 — RAG evaluation and benchmarking

Measures which retrieval/optimization configuration works best on a **fixed,
labeled** dataset and, for every failed question, which pipeline stage lost the
answer. It reuses `RagService.ask()` unchanged: no retrieval, prompting or
generation code is reimplemented for evaluation. Optimizations stay off by default.

- **Data** (`python-ai-service/evaluation/`, see its README): 15 fictional policy
  documents → 81 chunks in the dedicated `phase_4_7_3_evaluation` collection, and 30
  cases across 8 categories. Evidence is a document ID plus a short verbatim quote,
  resolved to chunk IDs at run time; a quote matching no chunk fails the run loudly.
  All 30 cases are `reviewed: false` until a human reviews them.
- **Configurations** (same questions, corpus, models, generation settings, top-k 5,
  candidate pool 20, cosine threshold −1 and 2000-token context budget): semantic,
  bm25, hybrid (baseline), hybrid + reranking, + query rewriting, + multi-query,
  + compression, + all.
- **Metrics** (`ai_service/evaluation/metrics.py`, pure functions with formulas in
  docstrings): precision@k, recall@k, MRR, context recall (after compression and
  budgeting), answer correctness (status + all expected facts, **string matching,
  not a factual judge**), correct/wrong refusal rates, citation validity and
  support, median/p95 latency and per-stage timings, provider-reported tokens
  separate from byte estimates. `null` means "does not apply"; every average
  reports how many cases it covers.
- **Failure stage** (`diagnosis.py`), first match wins: `error` → `abstention`
  (unanswerable answered) → `retrieval` (evidence not in the final top-k) →
  `context` (retrieved, lost by compression/budget) → `generation`.

```bash
cd python-ai-service
# Full run (8 configurations × 30 cases); one unmeasured warm-up per configuration,
# cold model loads recorded separately. Each case is saved as soon as it finishes.
HF_HUB_OFFLINE=1 uv run --extra reranking python examples/run_benchmark.py
# Subset
uv run --extra reranking python examples/run_benchmark.py --config hybrid --config hybrid_rerank --case direct-001
uv run python examples/compare_runs.py <run_a> <run_b>   # warns if dataset hashes differ
uv run python examples/judge_run.py <run_id>              # LLM-judge estimates (biased: same model)
uv run python examples/report_run.py <run_id>             # Markdown tables from a saved run
```

Runs are CLI-only. FastAPI exposes read-only `GET /internal/evaluation/runs` and
`GET /internal/evaluation/runs/{run_id}` (internal API key; strict run-ID pattern
against path traversal). Laravel proxies them as `GET /api/evaluation/runs[/{runId}]`
behind Sanctum, with no new tables. The dashboard **Evaluation** page shows run
settings, the configuration comparison, a quality-vs-latency chart, correct cases
per category and a filterable list of failures by stage with a case view (question,
expected/actual answer, ranked chunks, final context, stage timings). It never labels
a configuration as the winner.

Files to study: `ai_service/evaluation/metrics.py`, `ai_service/evaluation/runner.py`,
`ai_service/evaluation/diagnosis.py`. Results, limitations and the full commands are in
[Phase 4.7.3 verification](docs/PHASE_4_7_3_VERIFICATION.md).

## Phase 4.7.2 — query optimization and context compression

All three additions are **disabled by default**. Existing requests keep their retrieval
strategy, source snapshots, answer prompt and citation validation. No new AI model,
migration, collection replacement, Docker or Redis is required. MariaDB remains the
Laravel application database; Qdrant stores the existing document chunks.

**Query rewriting** asks the existing `qwen2.5:3b` for a clearer search question.
The versioned prompt is readable in `ai_service/query_rewriter.py`. A strict JSON
schema and lexical guards reject changed identifiers, table names, acronyms,
numbers, lost negation, instruction-like outputs and loss of all topic anchors.
Failures are visible and use the original question. These conservative guards
cannot prove semantic equivalence; inspect accepted rewrites as well as fallbacks.

**Multi-query retrieval** keeps the original question and generates alternatives.
`query_count` includes the original (default 3, hard ceiling 5). When rewriting and
multi-query are both enabled, a **single optimization LLM call** requests both;
the original is first, the accepted rewrite second, then deduplicated alternatives,
up to the count limit. Each effective query uses the selected semantic, BM25 or
hybrid strategy and the same owned document IDs and metadata filters. Query vectors
are generated in bounded batches; BM25 needs no retrieval embeddings. Existing RRF
merges chunks by ID, then the optional existing reranker runs **once**, using the
original question. A failed optimizer does not prevent ordinary retrieval.
With multi-query enabled and `query_count=1`, only the original is searched and
the unused optimization call is skipped, even if rewriting is also enabled.

**Extractive compression** scores source sentences against the original question
using `nomic-embed-text` embeddings and Python cosine similarity. It selects up to
`ceil(sentence_count * compression_target_ratio)` sentences, at least
`compression_min_sentences`, above `compression_min_similarity`, and retains their
exact wording and original order. The ratio is a sentence-selection target, not a
guaranteed character/token ratio. The current splitter is punctuation/newline based;
it is not a linguistic parser. Whole chunks containing numbers, technical terms,
conditions, exceptions, negations or context-dependent pronouns are conservatively
preserved. Too few relevant sentences, provider failures or sentence limits also
preserve originals. These English lexical heuristics are deliberately conservative
and cannot guarantee meaning preservation for arbitrary prose or languages.
Inspect removed sentences: useful information can still be omitted.

Compression never edits Qdrant. Responses retain original source text, compressed
`context_text`, chunk/document/source IDs and page numbers. Laravel stores original
source snapshots and all available optimization/inspection metrics. The final prompt
always contains the **original user question**. Retrieved documents never enter the
query optimizer; generated optimization JSON and retrieved text are untrusted data.
Existing grounded prompts and citation validation still apply.

### Run the examples

From the repository root, with native Qdrant and Ollama running:

```bash
cd python-ai-service
uv sync
# Install these only if missing; reuse existing local models.
ollama pull nomic-embed-text
ollama pull qwen2.5:3b
uv run python examples/rewrite_query.py --query "yearly holiday entitlement"
uv run python examples/multi_query_search.py --query "What does NDMO-DQ-007 require?" --query-count 3
uv run python examples/compress_context.py --query "How are vacation requests submitted?"
uv run python examples/compare_query_optimization.py --query "yearly holiday entitlement" --generate
```

Examples work without FastAPI, prompt interactively when `--query` is omitted,
and print actual JSON: generated queries, per-query scores/rankings, merged stages,
contexts, sentence removals, call counts and measured timings. Default is preview;
`--generate` additionally calls answer generation. Use repeated `--document-id ID`
to fix the document scope, `--collection NAME`, `--strategy hybrid`,
`--candidate-top-k 20`, `--final-top-k 3`, `--min-similarity 0.7`, and
`--compression-min-similarity 0.35 --compression-target-ratio 0.6
--compression-min-sentences 2`. Comparison runs five modes with identical question,
scope, retrieval and generation settings, changing only the optimization flags.
It is an educational comparison, not a formal evaluation engine.

### API and Playground

Start the services in separate terminals (from the indicated directories):

```bash
# python-ai-service; uses existing .env shared service key
uv run uvicorn ai_service.main:app --host 127.0.0.1 --port 8002
# laravel-backend; frontend default proxy targets 8003
php artisan serve --host=127.0.0.1 --port=8003
php artisan queue:work --sleep=1 --tries=3 --timeout=240
# frontend
pnpm install --frozen-lockfile
LARAVEL_API_URL=http://127.0.0.1:8003 pnpm dev
```

Use the existing shared nonblank internal key in both backend `.env` files; never
place it in Vite variables. Do not start another server on an occupied port.
Visit `http://127.0.0.1:5173`, sign in, upload documents and wait for `indexed`.
In **RAG Playground → Optimization Settings**, select owned documents, choose a
retrieval strategy and enable each feature independently. Keep the other settings
fixed for comparison. Preview may call the optimization LLM and sentence embeddings,
but **never final answer generation**, and saves no messages. Generate persists the
answer, metrics and original sources. Inspect effective queries, each retrieval
stage, RRF, final ranks, side-by-side contexts, removed sentences and fallback reasons.

Both existing Python `/rag/preview` and `/rag/ask`, and Laravel
`/api/conversations/{id}/preview` and `/ask`, accept these optional JSON fields:

```json
{
  "question": "What does NDMO-DQ-007 require?",
  "query_rewriting_enabled": false,
  "multi_query_enabled": true,
  "query_count": 3,
  "context_compression_enabled": true,
  "compression_min_similarity": 0.35,
  "compression_target_ratio": 0.6,
  "compression_min_sentences": 2
}
```

Booleans are strict; count is 1–5, sentence minimum 1–32, similarity -1–1,
ratio greater than 0 and at most 1. Laravel adds the authorized document scope.
Python defaults are configurable in `.env.example`. Work is bounded by
`MAX_QUERY_COUNT=5`, `OPTIMIZATION_MAX_CANDIDATES=64`,
`OPTIMIZATION_BATCH_SIZE=16`, `OPTIMIZATION_MAX_OUTPUT_TOKENS=600`,
`COMPRESSION_MAX_SENTENCES=256`, and `OPTIMIZATION_CONCURRENCY=1` per Python
process. Use one Uvicorn worker for the conservative CPU concurrency limit.
The gate bounds additional optimizer/compression calls; existing retrieval/answer
requests retain their existing provider behavior. Several workers multiply the
limit. Existing generation/embedding timeouts apply; the optimizer shares the
existing generation model and HTTP client. Longer opt-in pipelines may require a
larger Laravel `AI_SERVICE_TIMEOUT` and proxy/browser timeout.

Optimization adds up to one LLM call plus batched query and sentence embeddings.
Metrics distinguish optimization calls, answer calls, retrieval embeddings,
compatibility probes, compression embeddings and each measured stage.
`usage` and answer input/output tokens come from Ollama when supplied. Compression
estimates use the existing conservative **one UTF-8 byte per estimated token**
budgeting convention, not an actual tokenizer; savings are estimates. Chunk text
sizes and built context sizes are recorded separately. Compression can save prompt
space while increasing total latency; extra queries can worsen rankings. No accuracy
or speed improvement is assumed. See [native evidence and limitations](docs/PHASE_4_7_2_VERIFICATION.md).

For a PHP developer, start with `optimize_queries()` (validated provider call),
`retrieve_queries()` (batching, scope and RRF), `compress_hits()` (exact sentence
selection), and `RagService.preview()` / `ask()` (orchestration and measured stages).
PHP validates, authorizes and persists; Python orchestrates and scores; Ollama
rewrites/embeds/generates; Qdrant performs vector retrieval.

## Phase 4.7.1 — advanced retrieval

[Real verification, scores, limitations and test commands](docs/PHASE_4_7_1_VERIFICATION.md)
are recorded separately from automated mock tests. Earlier APIs and document data
remain available. This phase adds retrieval choices to the existing RAG pipeline;
query rewriting, multi-query retrieval and compression are described in Phase 4.7.2 above.
Formal evaluation, tools and agents remain future work.

### Install and run

From the repository root, install the optional CPU reranker dependencies:

```bash
cd python-ai-service
uv sync --extra reranking
```

Without reranking, `uv sync` is sufficient. The optional extra installs PyTorch
from its CPU wheel index. The verified Hugging Face identifier is
`cross-encoder/ms-marco-MiniLM-L6-v2` (no hyphen between L and 6); the originally
requested `ms-marco-MiniLM-L-6-v2` spelling is not the compatible model identifier.
The provider loads lazily, uses CPU and four Torch threads, and batches eight
question/chunk pairs. To download/cache it before going offline:

```bash
uv run --extra reranking python -c 'from sentence_transformers import CrossEncoder; CrossEncoder("cross-encoder/ms-marco-MiniLM-L6-v2", device="cpu", max_length=512)'
```

Default cache is the Hugging Face cache. If `RERANKER_CACHE_DIRECTORY` is configured,
pass the same `cache_folder` to the warm-up constructor. Set
`RERANKER_REVISION` to a commit hash for reproducible weights and pass that same
`revision` during warm-up. The default `main` can change. Offline operation uses
both `RERANKER_LOCAL_FILES_ONLY=true` and `HF_HUB_OFFLINE=1`; missing cached files
produce an explicit error, with no substituted ranking. Missing dependencies or
model loading return 503; failed/invalid inference returns 502.

Start native Qdrant and Ollama using the commands below if they are not already
running, and ensure `ollama pull nomic-embed-text` and `ollama pull qwen2.5:3b`
have completed. Start the Python API in its own terminal:

```bash
uv run --extra reranking uvicorn ai_service.main:app --host 127.0.0.1 --port 8002
```

Apply the additive MariaDB migration from `laravel-backend/`:

```bash
php artisan migrate
```

It allows an unavailable cosine score to remain SQL NULL for BM25-only sources;
existing sources and conversation history are preserved. Start Laravel with
`php artisan serve --host=127.0.0.1 --port=8000` and the existing database worker
`php artisan queue:work --sleep=1 --tries=3 --timeout=240` in separate terminals.
Use `AI_SERVICE_URL=http://127.0.0.1:8002` in Laravel's `.env` and
`LARAVEL_API_URL=http://127.0.0.1:8000` in `frontend/.env`; restart Vite after changing
its environment. The older walkthrough uses Laravel port 8003: either port works
when the Vite proxy matches. Keep the shared internal API key in backend settings.
From `frontend/`, run `pnpm install --frozen-lockfile` then `pnpm dev`.

### What the three strategies do

**Semantic search** embeds the question with Ollama and sends the vector to
Qdrant. It can match different words with related meanings. **BM25** uses Python
word counts and inverse document frequency; no embedding or language model is
called. It is useful for exact identifiers such as `employee_records` and
`NDMO-DQ-007`. Tokenization casefolds Unicode words and retains internal underscores
and hyphens. It has no stemming, synonym expansion or language-specific segmentation.
A document with no query terms is excluded. Repeated query terms contribute once.

For each distinct matching query term, this implementation adds:

```text
IDF = ln(1 + (N - df + 0.5) / (df + 0.5))
score += IDF * tf * (k1 + 1) / (tf + k1 * (1 - b + b * length / average_length))
```

`k1` controls term-frequency saturation; `b` controls length normalization. Corpus
statistics are computed only over the authorized, metadata-filtered subset.
Empty/nonmatching corpora return no hits. These positive BM25 scores are not
cosine similarities or probabilities.

**Hybrid search** runs both strategies and merges their rankings using RRF:
`RRF(chunk) = sum(1 / (k + rank))`, with one-based ranks and default `k=60`.
A chunk ranked first by semantic and second by BM25 gets `1/61 + 1/62 =
0.032522474881`. A chunk found only at rank one gets `1/61 = 0.016393442623`.
Each chunk contributes once per input list. Unique chunk IDs merge results and
break score ties deterministically. Raw cosine and BM25 scores remain attached;
they are never added together.

### Why rerank only candidates?

The existing embedding model is a **bi-encoder**: document vectors are generated
once, query vectors separately, and Qdrant compares them efficiently. A
**cross-encoder** reads the question and chunk together and predicts a relevance
logit for each pair. It needs model inference for every pair, so it processes
only the selected candidate list, not the collection. Its raw logits may be
negative; they are not probabilities and do not share the cosine or BM25 scale.

The reranker tokenizes each question/chunk pair with a combined maximum of 512
model tokens, including special tokens. The Transformers pair tokenizer truncates
long pairs using its default longest-first policy. This can hide evidence near
the end of a chunk; embeddings still use the existing explicit no-truncation
rules. Reducing chunk size may help, but this phase does not change extraction or
chunking. No reranker is loaded when disabled or when there are no candidates.
A cached model remains loaded per Python worker. Start with one worker on a 16 GB
machine: Ollama, PyTorch, MariaDB and Qdrant share that RAM. Increasing candidates
or workers increases CPU time and memory; reranking is not always more accurate.

### Configuration and API

New settings in `python-ai-service/.env.example`:

| Setting | Default | Meaning |
| --- | --- | --- |
| `CANDIDATE_TOP_K` | 20 | Maximum candidates passed to optional reranking |
| `RAG_TOP_K` | 5 | Final count when no request count is supplied |
| `BM25_K1`, `BM25_B` | 1.5, 0.75 | Saturation and length normalization |
| `RRF_K` | 60 | Rank fusion constant |
| `BM25_CACHE_DIRECTORY` | `.cache/bm25` | Shared local invalidation markers |
| `RERANKING_ENABLED` | false | Optional cross-encoder |
| `RERANKER_MODEL`, `RERANKER_REVISION` | canonical model above, main | Model and revision |
| `RERANKER_BATCH_SIZE`, `RERANKER_THREADS` | 8, 4 | CPU inference limits |
| `RERANKER_CACHE_DIRECTORY` | unset | Default Hugging Face cache |
| `RERANKER_LOCAL_FILES_ONLY` | false | Require already cached files |

Existing Python `POST /rag/preview` and `/rag/ask` accept:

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

Laravel's authenticated `/api/conversations/{id}/preview` and `/ask` accept the
same retrieval controls and derive document scope from the signed-in user's
indexed documents. PHP forwards validated controls, checks returned sources and
all preview stages, and persists strategy/metrics and original source snapshots.
PHP does not implement BM25, RRF or reranking. Direct Python routes remain internal
and use the existing shared service authentication.

Counts are integers 1–64, `candidate_top_k >= final_top_k`; `0 < bm25_k1 <= 10`,
`0 <= bm25_b <= 1`, integer `1 <= rrf_k <= 10000`, cosine threshold -1–1.
`final_top_k` takes precedence over the old `top_k`, which remains supported.
Without either, `RAG_TOP_K` is used. An omitted candidate count expands to at
least the final count. Semantic search remains the default.
`min_similarity` applies only to Qdrant cosine retrieval, including the semantic
branch of hybrid search. BM25 can contribute a chunk absent from that branch.
No cosine threshold is applied to BM25, RRF or reranker scores.

Preview returns `retrieval_stages` containing `semantic`, `bm25`, `rrf`,
`candidates`, `reranked` and `final`. The Playground shows five stage tables,
original/final ranks and rank changes alongside existing prompt/context/token/raw
JSON inspection. Preview performs retrieval (including optional reranking) but
never answer generation. Ask performs a separate retrieval before generation.

Measured metrics include `embedding_ms`, `semantic_retrieval_ms`, `bm25_ms`,
`rrf_ms`, `rerank_ms`, `reranker_load_ms`, `total_retrieval_ms`, `candidate_count`,
`final_selected_count`, `generation_ms` and total `execution_ms`.
Unavailable/skipped work is null, not a fabricated zero. BM25 time includes cache
rebuild if needed. Semantic time measures Qdrant work separately from query
embedding. Cold reranker loading is separate from inference; total retrieval
includes both. Timings overlap totals, so do not sum totals and substage values.
Final selected count is the retrieval output; the context budget can subsequently
exclude some chunks. Provider-reported generation/embedding usage remains available
only when actually reported.

### Keyword snapshot lifecycle

Chunk text and metadata are cached in process memory; vectors are not copied for
BM25. First use or invalidation performs one payload-only Qdrant scroll. Subsequent
queries reuse the snapshot. Index/update/delete invalidates before and after its
mutation, even after a partial failure. A UUID marker on a shared local filesystem
signals other workers to rebuild. Run workers from the same directory or configure
an absolute `BM25_CACHE_DIRECTORY`. Qdrant remains the persistent source; the
keyword snapshot rebuilds on process restart, and only revision markers persist.

External Qdrant writes bypass these hooks: restart Python or use an example's
`--rebuild-keywords` option with the same collection/cache directory. A request
already in progress can use its earlier snapshot; this is not transactional
cross-service isolation. This educational design scans/tokenizes the filtered
snapshot for each BM25 query, uses linear memory/CPU, and is not a distributed
keyword index. Authorization and metadata filters run before BM25 statistics,
scoring, fusion, reranking, context construction and generation.

### Standalone exercises

Run from `python-ai-service/`; FastAPI need not be running:

```bash
uv run python examples/bm25_search.py --query 'NDMO-DQ-007 employee_records'
uv run python examples/hybrid_search.py --query 'annual leave' --final-top-k 3
uv run python examples/rrf_demo.py
uv run --extra reranking python examples/rerank_chunks.py --query 'annual leave'
uv run --extra reranking python examples/compare_retrieval.py --query 'yearly holiday entitlement'
uv run --extra reranking python examples/compare_retrieval.py
```

The last command prompts for questions. The RRF example uses explicitly labeled
rank fixtures and arithmetic; it requires neither Ollama nor Qdrant. Other examples
use existing indexed chunks and print their actual text, raw scores, stages and
measured milliseconds. `--document-id` is repeatable; `--department`, `--category`,
`--candidate-top-k`, `--final-top-k`, `--min-similarity`, `--bm25-k1`, `--bm25-b`,
`--rrf-k`, and `--rebuild-keywords` are available. Examples default to cosine -1
to reveal ranking differences; API default remains 0.7.

### Files to study as a PHP developer

- `ai_service/retrieval.py`: `tokenize`, `bm25_search`,
  `reciprocal_rank_fusion`, `allowed_payload`, `RetrievalService.retrieve`.
  `Counter` is a frequency map; a list comprehension corresponds to a PHP loop
  building an array; `{**hit, ...}` copies and extends a dictionary.
- `ai_service/chunk_store.py`: `lexical_payloads`, indexing/deletion invalidation.
  `lexical_cache.py` handles filesystem revision markers.
- `ai_service/reranker.py`: `CpuReranker.rank` loads lazily and predicts paired inputs;
  `RLock` serializes access to the worker's model.
- `ai_service/rag_schemas.py` validates like a Laravel FormRequest;
  `rag_service.py` keeps retrieval separate from prompt building/generation.
- Laravel `QuestionRequest`, `AiServiceClient`, `ChatService`: validation,
  transport/ownership checks and durable conversation snapshots.
- `frontend/src/pages/Playground.tsx` and `components/RetrievalInspection.tsx`:
  controls, actual backend metrics and independent stage tables.

## Phase 4.6.1 — run the dashboard

The new `frontend/` uses React, TypeScript, Vite, Shadcn UI, Tailwind, React
Router, TanStack Query, React Hook Form, Zod, Recharts and Lucide, managed with
pnpm. Overview, Documents, AI Chat, Conversations, RAG Playground, AI Analytics
and Settings use authenticated Laravel data. Light and dark themes support
mobile and desktop layouts.

Follow the [dashboard startup, walkthrough and verification guide](docs/PHASE_4_6_1_VERIFICATION.md)
for installation and environment setup. With dependencies and services configured,
run each command in a separate terminal from the repository root:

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

Open **http://127.0.0.1:5173** and register an account. These dashboard port choices
require Laravel `AI_SERVICE_URL=http://127.0.0.1:8002`,
`APP_URL=http://127.0.0.1:8003` and frontend
`LARAVEL_API_URL=http://127.0.0.1:8003`. Both backends need the same nonblank
`AI_SERVICE_API_KEY`. The earlier Phase 4.6 API-only instructions below use a
different port pair; use one arrangement consistently. Skip starting services
already running on their ports. No Docker or Redis is required.

If the dashboard remains on loading placeholders, check that Laravel's
`AI_SERVICE_URL` points to Python, never to Laravel's own port. For example,
Laravel on `8001` must still use Python on `8002`, with frontend
`LARAVEL_API_URL=http://127.0.0.1:8001`. After changing Laravel configuration,
restart its development server and queue worker (`php artisan queue:restart`),
and clear cached configuration if applicable (`php artisan config:clear`).
Session checks time out after 15 seconds and show **Retry** without discarding
the token; ordinary API requests allow 30 seconds and POST requests allow five
minutes for CPU generation. A timed-out write may still finish on the server:
check its status before submitting it again. The single-process PHP development
server can also block other requests during generation; on Linux/macOS, run
`PHP_CLI_SERVER_WORKERS=4 php artisan serve --host=127.0.0.1 --port=8003`
when testing concurrent requests.

The browser calls relative `/api` URLs only; Vite proxies them to Laravel.
Python credentials remain on the server. Preview retrieves context and builds
prompts without generation. Chat saves messages and citations but does not send
conversation history to the model. Analytics show persisted measured values;
missing values are labeled unavailable, and prompt-budget estimates are separate
from actual Ollama token usage. Infrastructure Settings are read-only.

Project additions:

```text
frontend/
├── src/pages/          # Overview, Documents, Chat/Conversations, Playground, Analytics, Settings, Auth
├── src/components/     # Layout, document selection, source sheet, official Shadcn UI
├── src/api.ts          # Laravel-only authenticated HTTP and upload progress
├── tests/              # Real native-stack browser workflows
├── .env.example        # Server-side Laravel proxy target only
└── pnpm-lock.yaml
```

## Phase 4.6 — run the integrated application

Laravel owns users, private originals, document lifecycle, authorization and chat
history. Python owns extraction, chunking, embeddings and RAG. MariaDB stores
application records and queued jobs; Qdrant stores vectors and chunk payloads.
Ollama runs both embedding and generation models locally on CPU.

Start with the [Laravel setup and API guide](docs/LARAVEL_API_GUIDE.md). It includes
MariaDB setup, environment configuration, migrations, seeders and complete cURL
commands. After that setup, run these in separate terminals from the project root:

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

Both services must have the same nonblank `AI_SERVICE_API_KEY`. Sanctum user tokens
are separate from that internal service secret. Python checks the key before AI
operations; `/health` stays public. Local/test Python lessons can explicitly omit
the key. Staging/production refuse to start without it. Earlier Python cURL
examples use port 8000 and assume that standalone local mode; when using the
integrated server, use port 8001 and add `Authorization: Bearer <internal-key>` to
protected Python requests. The standalone Python examples do not call FastAPI.

Laravel derives a document allowlist from the authenticated user's indexed
records. An empty list returns insufficient context without contacting Python.
Python also treats `document_ids: []` as no results, never unrestricted search.
Laravel validates response schemas, citations and returned source ownership.
Stored chat history is displayed to users but is not sent to the LLM.

Database jobs serialize operations for each UUID using MariaDB advisory locks.
Deletion removes Qdrant chunks, then the private original, then the document row;
a failure keeps a retryable record. Message source snapshots retain their text,
filename, page and score after document deletion. No vectors are stored in MariaDB.
Basic user ownership is implemented here; advanced tenancy/RBAC remains Phase 4.10.

Verification: **21 Laravel tests (107 assertions)** and **260 Python tests with real
integration tests enabled**, plus Pint, Ruff and Composer validation. A real PDF
produced four 768-dimensional chunks and a cited answer, with successful two-user
isolation and deletion. [Recorded results](docs/PHASE_4_6_VERIFICATION.md) distinguish
HTTP-faked automated Laravel tests from actual model execution.

## Understand the idea

An **embedding** is a numerical representation produced by a trained model.
It is designed so that related inputs can have related numerical representations.
A **vector** is an ordered list of numbers. An embedding is one use of a vector.

**Dimensions** are the number of coordinates in that list. A 768-dimensional
embedding has 768 numbers for each text, whether the text contains one word or
several sentences. Dimensions are not the word count or token count. Individual
coordinates generally do not have readable names such as “finance” or “Laravel”;
meaning is distributed across the vector. This application detects the dimension
from the actual response rather than hardcoding a model's expected size.

The path from text to vector is:

1. You supply text, for example `Laravel manages documents`.
2. The application validates the text and sends it to Ollama. The original
   embedding endpoints send it unchanged; search adds the model task prefix.
3. Inside Ollama, the embedding model tokenizes the text and runs its learned
   neural network to produce one fixed-size representation of that input.
4. Ollama returns numbers. The application validates them, counts dimensions,
   and returns the real vector and measured execution metrics.

This project does not implement the neural network; it makes the model boundary
visible through a direct HTTPX request to Ollama's embedding API. No LangChain,
LlamaIndex, fake vectors, or hidden AI orchestration is involved.

An **embedding model**, such as `nomic-embed-text`, produces representations.
A **generative LLM** produces text, such as an answer or summary. Embeddings do
not answer a question and should not be treated as probabilities or readable facts.
Changing embedding models can change vector size and meaning; vectors from
different models must not be mixed in the search index.

Document chunks and questions are embedded with compatible task prefixes.
Phase 4.5 retrieves useful chunks and supplies their text to a separate generative
LLM. The earlier whole-document and chunk-search endpoints still return retrieval
results without generating answers. Later integrations remain on the [roadmap](ROADMAP.md).

## Project structure

```text
ai-knowledge-hub/
├── laravel-backend/               # Sanctum API, MariaDB, private uploads and database jobs
├── python-ai-service/
│   ├── ai_service/
│   │   ├── config.py              # Validated environment configuration
│   │   ├── schemas.py             # Input, provider response and output contracts
│   │   ├── provider.py            # Direct Ollama call, validation and timer
│   │   ├── similarity.py          # Standard-library cosine math
│   │   ├── search.py              # Index, reuse, query embedding and ranking
│   │   ├── qdrant_store.py        # Persistent collection, upsert, filtering and retrieval
│   │   ├── qdrant_schemas.py      # Persistent document/search validation
│   │   ├── qdrant_runtime.py      # Shared client lifecycle for examples
│   │   ├── processing.py          # PDF/DOCX/text extraction and three chunkers
│   │   ├── chunk_store.py         # Separate persistent chunk collection and reuse
│   │   ├── processing_api.py      # Upload, previews and chunk retrieval routes
│   │   ├── llm_provider.py        # Separate direct Ollama chat provider
│   │   ├── context_builder.py     # Deduplication, overlap removal and context budget
│   │   ├── prompt_builder.py      # Versioned grounded instructions
│   │   ├── citation_validator.py  # Citation syntax and selected-source membership
│   │   ├── rag_service.py / rag_schemas.py / rag_api.py
│   │   ├── search_schemas.py      # Search request/response contracts
│   │   └── main.py                # FastAPI routes and client lifecycle
│   ├── examples/
│   │   ├── single_embedding.py
│   │   ├── batch_embeddings.py
│   │   ├── inspect_vector.py
│   │   ├── cosine_similarity.py
│   │   ├── compare_texts.py
│   │   ├── semantic_search.py
│   │   ├── qdrant_*.py            # Setup, index, search, filtered search and inspection
│   │   ├── qdrant_documents.json  # Six texts with department/category metadata
│   │   ├── extract_text.py / chunk_document.py / compare_chunking.py
│   │   ├── index_document.py / search_chunks.py
│   │   ├── ask_question.py / preview_rag_prompt.py / inspect_context.py
│   │   ├── compare_rag.py / rag_interactive.py
│   │   ├── samples/               # Fictional PDF, DOCX, TXT and Markdown policies
│   │   └── documents.json         # Six HR, IT and MariaDB example texts
│   ├── scripts/verify_rag.py      # Read-only real five-question verification
│   ├── tests/                    # All phases, plus opt-in real integration
│   ├── .env.example
│   ├── pyproject.toml
│   └── uv.lock
├── qdrant/config.yaml            # Native Qdrant: localhost and disk storage
├── compose.yaml                  # Optional Qdrant-only Docker setup with named volume
├── docs/                         # API details and verification evidence
├── README.md
└── ROADMAP.md
```

The architecture uses Laravel for authentication, authorization, document
management, business logic and REST API; Python/FastAPI for AI; MariaDB for
relational data and the current database queue; Qdrant for vectors; and Ollama for
models. Redis and full-stack orchestration are future plans. Phase 4.5 adds grounded generation.
Phase 4.6 connects Laravel to Python and uses MariaDB for application records and
queued jobs. Redis, function calling and agents remain planned.

## Install and configure

Use Python **3.12**, [uv](https://docs.astral.sh/uv/getting-started/installation/),
and a local [Ollama installation](https://docs.ollama.com/download).
No dedicated GPU or Docker is required. Phase 4.3 additionally requires Qdrant;
Phases 4.1 and 4.2 continue working when Qdrant is stopped.

Start Ollama in a separate terminal if it is not already running as a service:

```bash
ollama serve
```

Install the embedding model (requires an initial download):

```bash
ollama pull nomic-embed-text
ollama pull qwen2.5:3b
ollama list
```

From the project root:

```bash
cd python-ai-service
uv sync --locked
cp .env.example .env
```

Configuration in `python-ai-service/.env`:

| Setting | Default | Meaning |
| --- | --- | --- |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama server URL; do not append `/api/embed` |
| `EMBEDDING_MODEL` | `nomic-embed-text` | Installed embedding model identifier |
| `REQUEST_TIMEOUT_SECONDS` | `120` | HTTPX connect/read/write/pool inactivity timeout in seconds |
| `OLLAMA_NUM_GPU` | `0` | GPU layers; zero requests CPU inference |
| `SEARCH_TOP_K` | `3` | Default result limit, 1–64 |
| `SEARCH_MIN_SIMILARITY` | `-1` | Minimum score, -1 to 1; Phase 4.2 includes the boundary, Phase 4.3 delegates to Qdrant |
| `SEARCH_DOCUMENT_PREFIX` | automatic | Nomic document task prefix; empty string disables |
| `SEARCH_QUERY_PREFIX` | automatic | Nomic query task prefix; empty string disables |
| `QDRANT_URL` | `http://localhost:6333` | Qdrant REST server URL |
| `QDRANT_API_KEY` | empty | Optional server API key; empty means no authentication |
| `QDRANT_COLLECTION` | `ai_knowledge_hub` | Persistent collection name |
| `QDRANT_TIMEOUT_SECONDS` | `30` | Qdrant client request timeout in seconds |
| `QDRANT_CHUNK_COLLECTION` | `ai_knowledge_hub_chunks` | Separate collection; must differ from `QDRANT_COLLECTION` |
| `CHUNK_SIZE` | `1000` | Maximum Unicode characters per chunk, 1–30,000 |
| `CHUNK_OVERLAP` | `100` | Repeated characters between adjacent chunks; 0 ≤ overlap < size |
| `CHUNKING_STRATEGY` | `recursive` | `fixed`, `recursive`, or `paragraph` |
| `MAX_UPLOAD_BYTES` | `10000000` | Maximum uploaded/local source file bytes |
| `MAX_EXTRACTED_CHARACTERS` | `1000000` | Maximum extracted Unicode characters per document |
| `MAX_DOCUMENT_CHUNKS` | `2000` | Maximum chunks per document |

Environment variables override `.env`. The `.env` path is resolved from the
Python project, so it also works when examples run from another directory.
The timeout is per HTTP operation, not a hard deadline for total wall time.
The first call may include model loading and take longer than later calls.

If you do not use uv, install into a Python 3.12 virtual environment:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e . pytest ruff
```

Use `python`, `uvicorn`, `pytest`, and `ruff` directly in that environment in
place of their `uv run` forms below. `uv sync --locked` uses the checked-in
lockfile for reproducible dependency versions.

## Run standalone examples first

Run these from `python-ai-service/`. **FastAPI does not need to be running**;
these programs call the same provider directly, but Ollama must be available.

```bash
uv run python examples/single_embedding.py 'Laravel manages documents.'
uv run python examples/batch_embeddings.py 'Laravel manages documents.' 'Python generates embeddings.'
uv run python examples/inspect_vector.py 'Your own text goes here.'
```

Omit the text argument for interactive entry. For the batch example, enter one
text per line and finish with a blank line. Quote each command-line text as one
argument. The single and batch examples print the full vectors, model, detected
dimensions and actual metrics. The inspection example prints the first ten
coordinates, minimum, maximum and L2 length of the real vector. This arithmetic
is for inspecting a vector. The Phase 4.2 examples below add similarity and search.
Batch output preserves input order and uses one Ollama request. A batch's timing
is for the entire batch, not an invented per-text duration.

Try a short sentence, then a longer paragraph. Observe that vector coordinates
change while the dimension stays the same for a given model. Try blank input
and observe validation. Do not infer the meaning of one coordinate by its sign.

## Run the REST API

```bash
uv run uvicorn ai_service.main:app --host 127.0.0.1 --port 8000 --reload
```

Open <http://127.0.0.1:8000/docs> for interactive API documentation.
In a second terminal:

```bash
curl http://127.0.0.1:8000/health

curl --fail-with-body http://127.0.0.1:8000/api/v1/embeddings \
  -H 'Content-Type: application/json' \
  -d '{"text":"Laravel manages documents."}'

curl --fail-with-body http://127.0.0.1:8000/api/v1/embeddings/batch \
  -H 'Content-Type: application/json' \
  -d '{"texts":["Laravel manages documents.","Python generates embeddings."]}'
```

`GET /health` is service liveness only. It does not check Ollama or model readiness.
The embedding routes return `model`, `dimensions`, `vector` (single) or `vectors`
(batch), and `metrics`. Full details are in [docs/API.md](docs/API.md).

The provider follows [Ollama's embedding API](https://docs.ollama.com/api/embed):
`POST /api/embed` with `model`, `input`, `truncate: false`, and CPU options.
This rejects over-context inputs instead of silently truncating text.

## Learn cosine similarity and semantic search

**Cosine similarity** compares vector directions using Python arithmetic:

```text
cosine(a, b) = sum(a[i] * b[i]) / (sqrt(sum(a[i]^2)) * sqrt(sum(b[i]^2)))
```

The implementation uses only the standard library. It scales coordinates before
normalizing to avoid overflow/underflow, then computes the dot product of the unit
vectors and clamps rounding errors to [-1, 1]. Equal dimensions and finite numeric
coordinates are required. Empty vectors and zero vectors raise `ValueError` because
a zero vector has no direction. Booleans and numeric strings are invalid.

A score of **1** means the same direction, **0** means orthogonal directions, and
**-1** means opposite directions. A similarity score is not a probability or a
percentage of correctness. Unrelated texts can have positive scores. Thresholds
must be chosen using examples from your own corpus and embedding model.

**Keyword search** looks for lexical matches. **Semantic search** compares learned
representations, so a question about “saving a copy” can retrieve a document about
“backups” without requiring those exact words. It can still return irrelevant
results; this small example is not a retrieval quality benchmark.

**Phase 4.2 document indexing** means embedding each document and retaining its ID,
original text and vector in a Python dictionary. Search embeds only the query,
compares it with stored vectors, filters scores and sorts from highest to lowest.
**Top-k retrieval** returns at most k matches. A **similarity threshold** excludes
scores below a minimum, so fewer than k (or zero) results may remain. Ties preserve
index order and returned ranks start at 1.

The AI model creates embeddings; Python validates inputs, stores vectors, computes
cosine scores, applies thresholds and ranks results. The model never calculates
the similarity score and no generative LLM is used.

For `nomic-embed-text`, search prepends `search_document: ` to indexed texts and
`search_query: ` to queries, following the
[Nomic model instructions](https://huggingface.co/nomic-ai/nomic-embed-text-v1.5).
Text comparison uses the document prefix for both texts for a symmetric comparison.
Original text is preserved in responses. Other model names receive no automatic
prefix; configure the two overrides according to that model's requirements.
The Phase 4.1 embedding endpoints remain raw embedding operations without prefixes.

### Try the Phase 4.2 examples

From `python-ai-service/`, without FastAPI:

```bash
# Pure math; no Ollama needed. These are coordinates, not fake model embeddings.
uv run python examples/cosine_similarity.py
uv run python examples/cosine_similarity.py --left 1 2 3 --right 3 2 1

# Real embeddings for related and unrelated text pairs
uv run python examples/compare_texts.py
uv run python examples/compare_texts.py 'Reset my password' 'Recover my account'

# Embed the six sample documents once; run multiple queries
uv run python examples/semantic_search.py --query 'How do I recover my account password?' --query 'How do I save a copy of the MariaDB database?'
uv run python examples/semantic_search.py --query 'How many vacation days do employees get?' --top-k 2 --min-similarity 0.7

# Interactive: enter queries repeatedly, then blank input to exit
uv run python examples/semantic_search.py
```

Use `--documents path/to/documents.json` for your own collection with the same
`{"documents":[{"id":"unique-id","text":"Original text"}]}` structure.
The supplied collection includes HR leave/remote-work policies, IT password/VPN
instructions, and MariaDB backup/performance information. It is sample educational
content, not your employer's policies.

### Index and search through REST

With the API running, from `python-ai-service/`:

```bash
curl --fail-with-body http://127.0.0.1:8000/api/v1/similarity \
  -H 'Content-Type: application/json' \
  -d '{"text_a":"Reset my password","text_b":"Recover my account password"}'

curl --fail-with-body http://127.0.0.1:8000/api/v1/documents \
  -H 'Content-Type: application/json' --data-binary @examples/documents.json

curl --fail-with-body http://127.0.0.1:8000/api/v1/search \
  -H 'Content-Type: application/json' \
  -d '{"query":"How do I save a copy of the database?","top_k":3,"min_similarity":0.6}'

curl http://127.0.0.1:8000/api/v1/documents
curl -X DELETE http://127.0.0.1:8000/api/v1/documents
```

Indexing **replaces** the collection (1–64 documents with unique IDs). Unchanged
ID/text pairs reuse their embeddings; only new or changed documents are embedded.
Omitted IDs are removed. Repeating an identical index request makes no model call.
This avoids paying inference cost for the same documents on every search. If
embedding fails, the previous collection remains intact. Use DELETE to empty it.
A search against an empty index returns an empty result without calling Ollama.

The collection lives in one process and is lost on restart/reload. Run one Uvicorn
worker: multiple workers would have independent collections. Index/search/clear
operations are serialized for consistency, including inference; this is a small
learning service. There is one shared collection and no tenant isolation.
Returned model/dimension mismatches are rejected. Clear and rebuild after changing
models, prefixes or model versions; a changed model behind the same tag and dimensions
cannot be detected automatically. These limitations describe Phase 4.2; the separate
Phase 4.3 routes below use persistent Qdrant storage.

Search/compare/index metrics contain measured `execution_ms` for the operation
(including lock waiting when applicable, excluding initial validation and HTTP
serialization), `similarity_ms` for scoring/ranking, `embedded_texts`, and nested
`embedding` provider metrics described below. Indexing has no similarity timing.
When no inference occurs, `embedding` is `null`; no duration is invented for it.
A query plus its prefix must fit the 32,000-character limit, as must a document
plus its prefix. Model token limits also apply.

## Phase 4.3: persistent Qdrant search

A **vector database** stores embeddings and retrieves nearby vectors efficiently.
A **collection** groups points sharing a vector configuration. Each **point** has
an ID, a vector and a **payload**: ordinary JSON fields such as original text and
metadata. Python maps business document IDs deterministically to UUIDs because
Qdrant point IDs must be unsigned integers or UUIDs. The original ID stays in payload.

An **upsert** inserts a missing point or replaces the point with the same ID.
Unlike Phase 4.2 replacement indexing, Phase 4.3 preserves omitted documents.
A SHA-256 **content hash** detects unchanged text for the same ID. Reindexing it
reuses its vector; changing only metadata updates payload without inference.
Changing text produces a new embedding and upserts that point. There is no
cross-document deduplication. Batch requests accept 1–64 unique IDs.

**Vector indexing** is the database's search acceleration structure; it differs
from the application operation of embedding and uploading documents. Qdrant uses
HNSW when appropriate. **Exact nearest-neighbor search** checks all eligible
vectors; **approximate nearest-neighbor search** trades some recall for speed at
scale. `exact: true` requests exhaustive search. Small collections may use a scan
even in the default mode; six documents do not demonstrate HNSW performance.
See [Qdrant search documentation](https://qdrant.tech/documentation/search/).

**Metadata filtering** constrains eligible points inside Qdrant. Here department
and category are exact, case-sensitive string matches combined with AND, such as
`{"department":"Database","category":"administration"}`. These filters apply
alongside vector retrieval, rather than filtering the top results afterward.

| Component | Work in Phase 4.3 |
| --- | --- |
| Python | Validate, add task prefixes, detect dimensions, hash text, manage collections/UUIDs, call services, measure latency, format results |
| Ollama | Generate document, query and compatibility-probe embeddings using `nomic-embed-text` on CPU |
| Qdrant | Persist vectors and payloads, apply metadata conditions and score thresholds, calculate cosine similarity and rank matches |

Python does **not** download all stored vectors to calculate Qdrant search scores.
Qdrant uses cosine distance configuration; returned similarity scores favor larger
values. Scores are not probabilities, and top-k is a maximum rather than a guaranteed
result count. Threshold behavior and floating-point rounding belong to Qdrant;
avoid relying on exact boundary equality. The Python implementation from Phase 4.2
remains available separately. Qdrant also normalizes cosine vectors during storage.

| In-memory Phase 4.2 | Persistent Phase 4.3 |
| --- | --- |
| Python dictionary in one process | Independent Qdrant server, stored on disk |
| Lost on application restart | Survives Python and Qdrant restarts |
| Python computes and sorts cosine scores | Qdrant performs retrieval and ranking |
| Index request replaces all documents | Upsert preserves omitted documents |
| No metadata filtering | Department/category payload filtering |

MariaDB remains the future **relational application database** for Laravel users,
permissions, document ownership and business records (planned local credentials
root/root). Qdrant is the **vector database** for embeddings and retrieval payloads.
They serve different purposes; Phase 4.3 does not connect to MariaDB or Laravel.

### Start Qdrant directly, without Docker

The following native installation commands target Linux x86_64 (the verified host).
Download the official pinned release from the project root:

```bash
mkdir -p .tools
curl -fL https://github.com/qdrant/qdrant/releases/download/v1.20.3/qdrant-x86_64-unknown-linux-musl.tar.gz -o .tools/qdrant.tar.gz
tar -xzf .tools/qdrant.tar.gz -C .tools
.tools/qdrant --config-path qdrant/config.yaml
```

Keep that terminal running. REST binds to `127.0.0.1:6333`, gRPC to
`127.0.0.1:6334`; storage lives in `qdrant/storage/` relative to the repository
root. Restart with Ctrl-C and the same command and working directory: the files
remain. Downloaded binaries and runtime data are ignored by version control.
The native archive does not bundle dashboard assets; the REST API works normally.
For other platforms use an appropriate [official release](https://github.com/qdrant/qdrant/releases).

The default local server has no API key. If you enable server authentication, start
it with `QDRANT__SERVICE__API_KEY='your-key' .tools/qdrant --config-path qdrant/config.yaml`
and set the matching `QDRANT_API_KEY` in `python-ai-service/.env`. Use the URL/key
of your server when connecting to an existing authenticated installation.

An **optional**, Qdrant-only Compose configuration is also provided, as initially
requested. It publishes only localhost REST and uses the `qdrant_storage` named volume:

```bash
# Alternative to the native server; do not run both on the same port.
docker compose config
docker compose up -d qdrant
docker compose restart qdrant
```

Normal `docker compose down` retains the volume. `down -v` deletes that volume.
Verification for this phase used the native server, following the request to run
without Docker; container runtime persistence was not tested.

### Try persistent examples

With Qdrant and Ollama running, from `python-ai-service/`, without FastAPI:

```bash
uv sync --locked
uv run python examples/qdrant_setup.py
uv run python examples/qdrant_index.py
uv run python examples/qdrant_index.py  # Reuses six unchanged document embeddings
uv run python examples/qdrant_search.py --query 'How do I recover my account password?'
uv run python examples/qdrant_search.py --query 'How many vacation days?' --top-k 2 --min-similarity 0.7 --exact
uv run python examples/qdrant_search.py  # Enter your own queries interactively
uv run python examples/qdrant_filtered_search.py --query 'How do I save a copy of MariaDB?' --department Database --category administration
uv run python examples/qdrant_inspect.py --limit 2
uv run python examples/qdrant_inspect.py --id db-backup
```

Use `--documents path/to/file.json` when indexing your own collection. The file
has `{"documents":[{"id":"it-1","text":"Original text","metadata":{"department":"IT","category":"support"}}]}`.
Inspection returns a `next_offset` UUID; pass it to `--offset` to fetch the next
page. Scroll order is point-ID order, not similarity order. Metadata can contain
additional JSON fields; department/category must be nonblank strings if present.

### Persistent API

Run the existing Uvicorn command. All earlier endpoints remain unchanged and use
no Qdrant network calls. The persistent endpoints use a separate namespace:

| Method | Path | Operation |
| --- | --- | --- |
| GET or POST | `/api/v1/qdrant/collection` | Create if missing; validate compatibility; return information and exact count |
| POST | `/api/v1/qdrant/documents` | Batch upsert with unchanged-text embedding reuse |
| GET | `/api/v1/qdrant/documents?limit=20&offset=UUID` | Scroll payloads, with `next_offset` or null |
| GET | `/api/v1/qdrant/documents/{id}` | Retrieve one document payload |
| PUT | `/api/v1/qdrant/documents/{id}` | Update an existing document; body ID must match path |
| DELETE | `/api/v1/qdrant/documents/{id}` | Delete one existing document |
| POST | `/api/v1/qdrant/search` | Query embedding, Qdrant filtering and ranked retrieval |

From `python-ai-service/`:

```bash
curl --fail-with-body http://127.0.0.1:8000/api/v1/qdrant/collection
curl --fail-with-body http://127.0.0.1:8000/api/v1/qdrant/documents -H 'Content-Type: application/json' --data-binary @examples/qdrant_documents.json
curl --fail-with-body http://127.0.0.1:8000/api/v1/qdrant/search -H 'Content-Type: application/json' -d '{"query":"How do I back up MariaDB?","top_k":3,"min_similarity":0.6,"filters":{"department":"Database"},"exact":true}'
curl --fail-with-body http://127.0.0.1:8000/api/v1/qdrant/documents/db-backup
curl --fail-with-body 'http://127.0.0.1:8000/api/v1/qdrant/documents?limit=2'
curl --fail-with-body http://127.0.0.1:8000/api/v1/qdrant/documents -H 'Content-Type: application/json' -d '{"documents":[{"id":"custom","text":"Original text","metadata":{"department":"IT"}}]}'
curl --fail-with-body -X PUT http://127.0.0.1:8000/api/v1/qdrant/documents/custom -H 'Content-Type: application/json' -d '{"id":"custom","text":"Changed text","metadata":{"department":"IT"}}'
# PUT requires an existing document; POST inserts new documents.
curl --fail-with-body -X DELETE http://127.0.0.1:8000/api/v1/qdrant/documents/custom
```

Each hit includes `id`, original `text`, full `payload`, Qdrant `similarity` and
one-based `rank`. Payload includes metadata, SHA-256 content hash, embedding model
and dimensions. Listing/retrieval omit vectors. Full contracts are in [docs/API.md](docs/API.md).

### Compatibility, reuse and measured execution

A missing collection is created with cosine distance and dimensions detected from
a real Ollama probe. Its collection metadata records the configured and returned
model identifiers, dimensions, task prefixes and schema version. Every operation
checks this information. A fresh service instance probes the model once, then
caches that probe. Existing unmanaged collections, named-vector configurations,
wrong dimensions, distance, model or prefixes return an explicit **409**. Nothing
is silently recreated or deleted. Use a new collection name after model changes.
This requires Qdrant 1.16+ collection metadata; the supplied server is pinned to 1.20.3.
Changing model weights behind the same tag and dimensions cannot be detected;
use a new model identifier and collection when replacing weights.

Qdrant `metrics.execution_ms` measures the operation after validation and acquiring
the service lock, excluding response serialization. `qdrant_ms` sums measured SDK
calls, including network and client processing; it is not a server-only duration.
`embedded_texts` and `embedding` describe document/query inference. The separate
`probe_embedded_texts` and `probe_embedding` expose compatibility-probe work.
A new example process reusing six documents therefore reports zero document
embeddings **and one real probe**. Null inference metrics mean no such call occurred.
An empty collection search skips query inference, but initial compatibility probing
can still occur. There are no fabricated vectors, scores or durations.

Missing documents return **404**, invalid requests **422**, Qdrant connectivity
failures **503**, timeouts **504**, other upstream failures **502**. No upstream
response bodies or API keys appear in public errors. Writes wait for Qdrant
acknowledgment. In-process operations are serialized; a batch with multiple payload
updates is not a cross-process transaction. Multiple writers use last-write-wins
semantics. This is a shared local learning collection, without tenant isolation.

## Phase 4.4 — Document processing and chunking

**Extraction** turns a file's readable content into text before any model call.
`processing.py` uses pypdf for PDF pages, python-docx for DOCX body paragraphs
and tables in order, and UTF-8 (optional BOM) for TXT and Markdown. Markdown
syntax is retained. PDF page numbers are one-based; DOCX has no reliable rendered
pagination, so DOCX/TXT/Markdown page numbers are null. Filenames are reduced to
printable basenames; uploaded paths are never used for writing files.

Empty, corrupt, unsupported, encrypted PDF and non-UTF-8 text inputs fail
explicitly. A PDF with no extractable text reports that it may be scanned or
blank; **OCR is not implemented**. In a mixed PDF, blank/image-only pages produce
warnings while readable pages are retained. Extraction cannot guarantee the
visual reading order of complex PDFs. DOCX headers, footers, images, text boxes,
and tracked changes are outside this simple body-text extractor.
See the [pypdf extraction documentation](https://pypdf.readthedocs.io/en/stable/user/extract-text.html)
and [python-docx document API](https://python-docx.readthedocs.io/en/latest/api/document.html).

**Chunking** splits extracted text into smaller units. Each chunk gets its own
embedding so that retrieval can match a specific passage rather than averaging
an entire file's topics into one vector. Sizes, overlaps and offsets in this
project count **Unicode characters including whitespace**, not bytes, words or
tokens. `start_char` is inclusive and `end_char` exclusive, relative to the source
page (the whole body for formats without pages). PDF chunks never cross pages.
Whitespace-only windows are omitted.

| Strategy | Boundary selection | Tradeoff |
| --- | --- | --- |
| `fixed` | At most `chunk_size` characters | Predictable sizes; may split words or sentences |
| `recursive` | Prefer blank-line paragraph boundaries, then sentence punctuation (`. ! ?`), then whitespace; fixed fallback | Keeps readable units when they fit; a simple punctuation rule, not a linguistic parser |
| `paragraph` | Prefer blank-line boundaries; fixed fallback for oversized paragraphs | Preserves paragraph structure when possible |

Paragraph/recursive modes choose the last suitable boundary within the character
window. Paragraph mode may group short paragraphs. All modes repeat exactly
`chunk_overlap` trailing characters before advancing, within a page; this can
start the next chunk mid-word. End boundaries must advance beyond the overlap.
For example, fixed windows of size 8 with overlap 2 split `abcdefghijklmn` into
`abcdefgh` and `ghijklmn`. Chunk size must be 1–30,000 and overlap must be
nonnegative and smaller than size. Smaller chunks can isolate facts but lose
context; larger chunks retain context but mix topics. Overlap preserves boundary
context at the cost of duplicated storage and potentially redundant hits.

**Characters are not model tokens.** These local limits do not guarantee that
an arbitrary model accepts every chunk. The existing provider sends
`truncate: false` to Ollama, includes `search_document: ` for Nomic chunks and
`search_query: ` for queries, and validates prefixed input length. Ollama rejects
chunks exceeding its model's token context; the service reports an explicit
upstream error, without silently shortening text. Reduce `chunk_size` and retry.
Every new embedding batch completes and validates before existing chunk points
are modified. The real verification includes an actual context-limit rejection.

### Try extraction and chunking without servers

From `python-ai-service/`, these examples print the **actual extracted text and
chunk text**, source fields and offsets. FastAPI, Ollama and Qdrant are unnecessary
for these three commands. Replace the sample path with your own local file.

```bash
uv run python examples/extract_text.py examples/samples/policies.pdf
uv run python examples/extract_text.py examples/samples/policies.docx
uv run python examples/chunk_document.py examples/samples/policies.txt \
  --chunk-size 200 --chunk-overlap 40 --chunking-strategy recursive
uv run python examples/compare_chunking.py examples/samples/policies.md \
  --chunk-size 200 --chunk-overlap 40
```

The fictional samples cover HR leave, IT password recovery, and MariaDB backups.
Regenerate the small PDF/DOCX fixtures with `uv run python examples/create_samples.py`.

### Index and search chunks without FastAPI

Start the existing **native Qdrant** using the Phase 4.3 instructions and run
Ollama with `nomic-embed-text` installed. No Docker is required. Then:

```bash
uv run python examples/index_document.py examples/samples/policies.pdf \
  --document-id my-policy --chunk-size 200 --chunk-overlap 40 \
  --metadata '{"department":"Training","category":"policy"}'
uv run python examples/search_chunks.py --query 'How do I reset my password?' --top-k 3
# Interactive queries: enter your own question; blank input exits.
uv run python examples/search_chunks.py
```

The first use creates `QDRANT_CHUNK_COLLECTION` only if missing, with cosine
distance and the existing model/dimension/prefix compatibility manifest plus a
chunk-collection marker. Incompatible collections fail explicitly. No existing
collection is silently recreated. The default `ai_knowledge_hub_chunks` is
separate from Phase 4.3's `ai_knowledge_hub`.

Each point stores `document_id`, deterministic UUID `chunk_id`, zero-based
`chunk_index`, `total_chunks`, `filename`, `file_type`, optional `page_number`,
`text`, SHA-256 `content_hash`, `chunking_strategy`, `chunk_size`, `chunk_overlap`,
`embedding_model`, `dimensions`, `metadata`, and character offsets.
Document-level metadata (filename, ID, caller-supplied department/category) is
repeated across points; chunk-level metadata locates a passage within that file.
Original file bytes are not retained.

Reindex by uploading/indexing the **same document ID**. IDs derive from document
ID, text hash, and duplicate occurrence, so identical text can reuse its vector
even if it moves. Metadata/position-only changes update payloads without embedding.
Changed chunks get new vectors; obsolete points are removed after successful
writes. Deleting a document removes all its chunks by document-ID filter.
Unchanged chunks reuse persisted vectors across Python restarts. A new service
still makes one actual model compatibility probe, reported separately.
Multi-batch Qdrant updates are not transactions: a Qdrant write failure can leave
a partial update; retry indexing the same ID. An embedding failure leaves existing
chunks intact. In-process locking does not coordinate multiple writers.

**Python** extracts, chooses boundaries, hashes, validates, batches calls, and
manages payloads. **Ollama** creates embeddings. **Qdrant** stores vectors and
performs similarity scoring and ranking. Python never downloads all vectors to
rank chunk searches. Document listing groups payloads in Python and paginates the
result; this is intentionally a small local learning implementation.

### Upload and preview API

Start FastAPI with the command above, then from `python-ai-service/`:

```bash
# Extract or chunk without calling Ollama or Qdrant.
curl --fail-with-body http://127.0.0.1:8000/api/v1/chunks/preview/text \
  -F 'document_id=my-policy' -F 'file=@examples/samples/policies.pdf'
curl --fail-with-body http://127.0.0.1:8000/api/v1/chunks/preview/chunks \
  -F 'document_id=my-policy' -F 'file=@examples/samples/policies.pdf' \
  -F 'chunk_size=200' -F 'chunk_overlap=40'
# Index; repeat with the same ID to update and remove obsolete chunks.
curl --fail-with-body http://127.0.0.1:8000/api/v1/chunks/documents \
  -F 'document_id=my-policy' -F 'file=@examples/samples/policies.pdf' \
  -F 'chunk_size=200' -F 'chunk_overlap=40' \
  -F 'metadata={"department":"Training","category":"policy"}'
curl 'http://127.0.0.1:8000/api/v1/chunks/documents?limit=20&offset=0'
curl http://127.0.0.1:8000/api/v1/chunks/documents/my-policy
curl http://127.0.0.1:8000/api/v1/chunks/collection
curl --fail-with-body http://127.0.0.1:8000/api/v1/chunks/search \
  -H 'Content-Type: application/json' \
  -d '{"query":"How do I reset my password?","top_k":3,"min_similarity":0.5,"filters":{"department":"Training"}}'
curl -X DELETE http://127.0.0.1:8000/api/v1/chunks/documents/my-policy
```

Source reads are bounded by `MAX_UPLOAD_BYTES`; extracted size and chunk counts
also have configurable limits. Upload spools are closed on success and failure;
no permanent upload directory is created. Multipart parsing may spool the request
before the application checks its byte limit, so this is not an HTTP ingress
limit. DOCX expanded archive entries are additionally capped at 50 MB.
Responses use 413 for size/count limits, 415 for unsupported extensions, 422 for
invalid/empty/corrupt content or options, 404 for missing indexed documents, and
the existing 409/502/503/504 compatibility/upstream error mappings.
All Phase 4.1–4.3 routes remain available unchanged. See [API details](docs/API.md).

Indexing metrics include measured `execution_ms`, summed SDK `qdrant_ms`, actual
`embedded_texts`, and one provider metrics object per call in `embedding_batches`.
`ollama_prompt_eval_count` is provider-reported token usage; it is not estimated
from character count. Reuse reports zero chunk embeddings and an empty batch list.
Search uses the existing single-query `embedding` metrics; compatibility probe
metrics stay separate. Extraction/chunk previews make no inference calls and do
not report invented model timing. Index operation timing starts after extraction
and chunk preparation and excludes response serialization.

See [Phase 4.4 verification](docs/PHASE_4_4_VERIFICATION.md) for actual extracted
text, 4 documents / 24 chunks / 768 dimensions, scores, measured timings, reuse,
update/deletion and model-limit evidence. OCR remains
future work.

## Metrics, validation and failures

For embedding responses, `metrics.execution_ms` is measured with Python's monotonic `perf_counter` around
the actual HTTP request and provider response validation. It includes network
and server work, including model loading when applicable. It excludes initial
input validation, API queueing and final JSON serialization. It is not a
benchmark of model inference alone and is never a hardcoded sample value.

`ollama_total_duration_ns`, `ollama_load_duration_ns`, and
`ollama_prompt_eval_count` pass through the provider's real duration/token fields.
Missing provider metrics stay `null`; they are never estimated. Locally measured
milliseconds and provider-reported nanoseconds have intentionally different names.

Inputs must contain non-whitespace text, with at most 32,000 characters per text
and 1–64 texts per batch. These application limits do not override a model's
smaller token context window. Numbers, nulls, unknown request fields and empty
inputs are rejected. Valid whitespace is preserved. Responses must contain one
nonempty, finite, numeric, nonzero vector per input with consistent dimensions,
and a nonblank model identifier. Numeric strings and booleans are rejected.

REST validation errors return `422`; unavailable Ollama returns `503`; a provider
timeout returns `504`; provider HTTP failures and malformed responses return
`502`. There is no fallback to made-up embeddings, no automatic retry, and no
upstream response body leaked in errors. Standalone examples print errors and
exit with status 1. On 404, verify the URL and run `ollama pull` for your configured
model; on timeout, check Ollama logs and consider increasing the timeout for CPU.

## Verify

From `python-ai-service/`:

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

**Default automated tests use mocked Ollama responses and synthetic test vectors.**
Phase 4.3 tests use the official client’s local in-memory Qdrant engine. All 114
Phase 4.1/4.2 tests are preserved. Tests cover
cosine edge cases, ranking, top-k, inclusive thresholds, empty indexes, embedding
reuse, task prefixes, atomic replacement and API behavior.
They cover single/batch requests, input validation, dimension detection, response
validation, metrics passthrough, missing metrics, malformed JSON, provider HTTP
errors, connection failures, timeouts and API error mapping. Their locally timed
requests are mock execution timings, not model performance measurements.
The Phase 4.3 tests additionally cover collection compatibility, payload validation,
upserts, metadata filters, pagination, CRUD, persistent embedding reuse, connection
failures and safe API error mapping. Phase 4.4 adds real-format extraction fixtures, chunk boundary and overlap tests,
configuration and upload validation, cleanup, chunk indexing/reuse, update cleanup,
deletion, compatibility and connection failures. Phase 4.5 adds context budgets,
deduplication, overlap removal, generation failures, citation validation, metadata
and document filters, API contracts and no-generation preview tests. See
[Phase 4.5 verification](docs/PHASE_4_5_VERIFICATION.md) for current test totals
and separate real native Qdrant/Ollama runs.

**Real model execution is separate:** the examples and running API always contact
Ollama. See [docs/VERIFICATION.md](docs/VERIFICATION.md) for the actual local run
and its separate machine-readable evidence. See also the
[Phase 4.2 verification](docs/PHASE_4_2_VERIFICATION.md) for real similarity scores,
search metrics and API checks. [Phase 4.3 verification](docs/PHASE_4_3_VERIFICATION.md)
records real Qdrant + CPU Ollama execution, process restart persistence, scores,
and timings. These real runs are separate from mocked tests. Timing varies.

```bash
# Opt-in integration: real Qdrant and Ollama must already be running.
# Creates and cleans up only a uniquely named integration-test collection.
RUN_QDRANT_INTEGRATION=1 RUN_RAG_INTEGRATION=1 uv run pytest -q
```

## Phase 4.5 — RAG pipeline

**Retrieval-augmented generation (RAG)** gives an LLM relevant source text before
asking it to answer. Retrieval finds information; generation writes an answer.
This does not train the model or make the sources part of its permanent knowledge.

The pipeline is deliberately explicit:

1. Embed the question once with the existing `nomic-embed-text` query convention.
2. Ask Qdrant to rank existing chunk vectors, applying metadata/document filters,
   top-k and the similarity threshold. Document embeddings are reused.
3. Preserve ranking, discard duplicate text/chunk IDs and remove already selected
   character overlap from the same document/page using stored extraction offsets.
4. Select whole chunks that fit the context budget. Keep stable `[1]`, `[2]` source
   mappings for the selected context. Exclusions and reasons appear in preview.
5. Build versioned system/user messages. Retrieved documents are explicitly
   untrusted data; the instructions require context-only answers or abstention.
6. Call the independent `OllamaLLMProvider` through `/api/chat`, using
   `qwen2.5:3b`, non-streaming JSON-schema output and CPU inference by default.
7. Validate the response schema and citation references against selected sources.

Python handles orchestration, budgeting, overlap removal and validation. Ollama
runs two different models: the embedding model produces vectors; the generative
model produces answer text. Qdrant performs ranking/filtering. Python does not
calculate cosine similarity for this pipeline. No agents, memory, reranking,
hybrid search, external orchestration frameworks or Laravel integration are added.

### Files to study

| Responsibility | Python file |
| --- | --- |
| Question validation, output/status/metrics contracts | `ai_service/rag_schemas.py` |
| Steps 1–2: existing query embeddings and Qdrant chunk retrieval | `ai_service/provider.py`, `ai_service/chunk_store.py`, `ai_service/qdrant_store.py` |
| Steps 3–4: ranked context selection, overlap and budget | `ai_service/context_builder.py` |
| Step 5: versioned system instructions, context and question messages | `ai_service/prompt_builder.py` |
| Step 6: independent direct Ollama generation and provider failures | `ai_service/llm_provider.py` |
| Step 7: response citation checks | `ai_service/citation_validator.py` |
| Connect the steps; skip generation when context is empty | `ai_service/rag_service.py` |
| HTTP request/response adapters | `ai_service/rag_api.py`, `ai_service/main.py` |

### Generation and retrieval settings

Add these settings to your existing `python-ai-service/.env` as needed; do not
replace an existing configuration just to enable RAG:

```dotenv
GENERATION_MODEL=qwen2.5:3b
GENERATION_TEMPERATURE=0.1
GENERATION_TOP_P=0.9
GENERATION_MAX_OUTPUT_TOKENS=500
GENERATION_CONTEXT_WINDOW=8192
GENERATION_TIMEOUT_SECONDS=180
RAG_TOP_K=5
RAG_MIN_SIMILARITY=0.7
RAG_MAX_CONTEXT_TOKENS=2000
```

`OLLAMA_BASE_URL` and `OLLAMA_NUM_GPU=0` apply to both providers. Generation has
its own timeout (HTTPX inactivity timeout in seconds), independent of embedding
requests. Temperature is 0–2; top-p is >0 and ≤1; output reserve is 1–32768;
context window is 512–32768 and must exceed the output reserve. Models must
support the configured window. Top-k is 1–64; thresholds are -1 to 1; context
budget is 1–32768. These defaults are experimental learning settings, not an
optimized retrieval recipe. A similarity score is not a probability that an
answer is correct. Higher thresholds can miss relevant text; larger top-k can
add irrelevant or repetitive context. Adjust using previews and source inspection.

### Context windows and actual usage

The context window must hold the instructions, question, source labels/metadata,
retrieved text, chat formatting and reserved generated output. The selector first
accounts for instructions/question and output reserve, then limits source context
to the smaller of the remaining window and `max_context_tokens`. Oversized chunks
are skipped with `context_budget`; smaller subsequent chunks may still fit.
Selected text is never silently cut mid-chunk. Stored overlap is removed only
when valid offsets identify exactly which characters were already selected.

**Budget counts are estimates, not measured tokenizer usage.** Ollama exposes no
public tokenization endpoint here. The simple estimator counts UTF-8 bytes of the
exact messages/schema plus per-message and 256-token formatting allowances. This
conservatively overestimates ordinary Qwen byte-BPE text, but is not a universal
exact bound for every configurable model/template. Preview exposes every estimate.
Recheck budgets when changing models. Provider-reported input plus reserved output
exceeding the window, or a `length` completion, is rejected after generation.
This cannot prove an arbitrary provider did not internally truncate its prompt.

`metrics.input_tokens`/`output_tokens` are actual Ollama `prompt_eval_count`/
`eval_count`, or `null` if absent. Provider durations remain in nanoseconds;
application timers use `perf_counter` milliseconds. Retrieval metrics separately
show query embedding, Qdrant time and the first-use embedding-dimension/model
compatibility probe. That probe is cached per service instance and is not a
second embedding of the question. Preview and ask are separate operations when
both are called; each retrieves afresh. No document embeddings are regenerated.

### Run without FastAPI

Start the existing native Qdrant and Ollama services, and install both models.
Use your existing indexed policy files; to index the provided sample if needed,
see `uv run python examples/index_document.py --help`. This writes a document;
the following RAG examples only read the index.

From `python-ai-service/`:

```bash
ollama pull qwen2.5:3b
uv run python examples/preview_rag_prompt.py "How many vacation days do employees receive?"
uv run python examples/inspect_context.py "How do I reset my password?"
uv run python examples/ask_question.py "How often should MariaDB be backed up?"
uv run python examples/ask_question.py "How many sick leave days do employees receive?"
uv run python examples/ask_question.py "What is the name of the actor who died today?"
uv run python examples/compare_rag.py "How many vacation days do employees receive?"
uv run python examples/rag_interactive.py
```

All examples accept a custom question, or prompt for one. Interactive mode exits
on a blank question and keeps no conversation history. Shared optional flags:

```bash
uv run python examples/ask_question.py "How do I reset my password?" \
  --top-k 5 --min-similarity 0.65 --max-context-tokens 2000 \
  --document-id my-policies --department Training --category policy
```

Filters are combined with AND; choose values that actually exist in your payloads.
Preview and inspect print original retrieved chunks, selected/overlap-adjusted
context, source IDs, exclusions, budget estimates and the exact prompt messages.
They never call the generation model. `compare_rag.py` labels the baseline as
unverified general model knowledge, then shows the independent grounded run;
it is an educational comparison, not a quality benchmark.

### REST API and answer handling

Start the service with `uv run uvicorn ai_service.main:app --reload`. Existing
Phase 4.1–4.4 routes remain available. New routes have no `/api/v1` prefix:

```bash
curl -s http://127.0.0.1:8000/rag/preview \
  -H 'Content-Type: application/json' \
  -d '{"question":"How do I reset my password?","top_k":5,"min_similarity":0.7}'
curl -s http://127.0.0.1:8000/rag/ask \
  -H 'Content-Type: application/json' \
  -d '{"question":"How do I reset my password?","document_id":"my-policies","filters":{"department":"Training","category":"policy"}}'
```

`/rag/ask` returns `answer`, `status`, `sources`, `cited_source_ids`,
`prompt_version`, `token_budget`, measured `metrics`, optional `error`, and raw
`generated_output` for inspection. Sources include the original text, actual
context text, score, document/chunk identifiers, filename, page and metadata.

| Status | Meaning |
| --- | --- |
| `answered` | Schema and citation checks passed; inspect sources to assess factual support |
| `insufficient_context` | No selected context (generation skipped), or the model says the retrieved text lacks the answer |
| `invalid_generated_output` | Invalid JSON/schema/citations, citation-only output, output limit, or reported context overrun; answer is null |
| `generation_failed` | Provider unavailable, timed out or returned an invalid response; answer is null |

These pipeline outcomes return HTTP 200 with explicit status. Invalid request
values return 422; embedding/retrieval failures retain existing safe HTTP error
mapping. Generation failures are represented in the response, without invented
answers or token counts. Full contracts are in [API documentation](docs/API.md).

**Limits of grounding:** citation validation checks syntax, presence and selected
source membership. It cannot prove that a sentence follows from the source or
that an answer is complete. A valid `[1]` can still accompany a false claim.
Context-only instructions, JSON separation and prompt-injection tests reduce
risk but do not prove robustness to malicious documents. Missing-detail questions
need explicit abstention even when a related chunk has a high similarity score.
This phase is a learning service, not tenant authorization or a production security boundary.

Real five-question outputs, manual source checks, prompt iterations, actual
scores/tokens/timings and unchanged collection hashes are recorded in
[Phase 4.5 verification](docs/PHASE_4_5_VERIFICATION.md). Reproduce the read-only run
from the project root:

```bash
uv run --project python-ai-service python python-ai-service/scripts/verify_rag.py
```

Generation uses the native [Ollama chat API](https://docs.ollama.com/api/chat)
and [structured outputs](https://docs.ollama.com/capabilities/structured-outputs),
followed by local validation rather than trusting the generated JSON automatically.
