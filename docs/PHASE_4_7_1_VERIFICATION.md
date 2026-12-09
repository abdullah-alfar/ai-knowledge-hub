# Phase 4.7.1 — verification

Verified on 2026-12-09 with existing native Qdrant, Ollama, MariaDB, Laravel and
Vite services. No Docker or Redis was required. This is a small educational
experiment, not a formal evaluation benchmark or a claim of universal improvement.

## Automated checks versus model execution

Automated Python tests use mock providers/in-memory clients as appropriate; their
fixture scores are not real model results. Separate native integrations and the
experiment below actually called Qdrant/Ollama and the CPU cross-encoder.

| Check | Result |
| --- | --- |
| Python default suite | 275 passed, 3 native integrations skipped; one pypdf warning |
| Explicit native Qdrant, processing and RAG integrations | 3 passed in 79.51 s |
| Laravel | 27 passed, 166 assertions |
| Frontend unit tests | 12 passed across 3 files |
| Browser suite | 4 passed, 1 skipped in 34.3 s |
| Ruff lint/format, Pint, ESLint, Prettier, Composer validation | Passed |
| TypeScript + Vite production build | Passed |

The browser suite includes a live register/upload/index/chat/citation/reload/
ownership/preview/analytics/delete/logout/login journey, two session recovery
regressions, and a mocked advanced retrieval controls/inspection regression.
The existing outage scenario requires a separate deliberately broken QA server
and was skipped; active services were not stopped. The inspection test explicitly
labels its mocked scores. An initial browser failure exposed an unnamed prompt
tab panel; adding an accessible label fixed it and the full suite was rerun.

Run from the repository root:

```bash
cd python-ai-service
uv run --extra reranking pytest -q
RUN_QDRANT_INTEGRATION=1 RUN_RAG_INTEGRATION=1 uv run --extra reranking pytest tests/test_qdrant_integration.py tests/test_processing_integration.py tests/test_rag_integration.py -q
uv run --extra reranking ruff check .
uv run --extra reranking ruff format --check .
cd ../laravel-backend
php artisan test
vendor/bin/pint --test
composer validate --no-check-publish
cd ../frontend
pnpm test
pnpm lint
pnpm exec prettier --check src tests
pnpm build
pnpm exec playwright test
```

Browser tests require the native stack, database queue worker, and frontend dev
server. CPU model dependencies are optional for ordinary retrieval; the reranking
extra is necessary for actual cross-encoder execution.

New tests cover BM25 formula/tokenization and exact identifiers; zero matches;
RRF arithmetic, deduplication, ties and score preservation; candidate limits;
allowlists and metadata filters before ranking for all strategies; empty scopes;
cache rebuild/reuse after updates/deletion; reranking toggles and failure paths;
nullable timing metrics; legacy API requests; PHP forwarding/source ownership and
persistence; frontend controls, raw logits and ranking changes. Earlier tests remain.

## Live experiment and reproducibility

Raw evidence: [phase_4_7_1.json](verification/phase_4_7_1.json). It contains all
extracted fixture text, chunk IDs, payloads, stage scores/ranks, provider usage,
measured timings, context/prompts, answers and original-collection hashes.

The isolated collection `phase_4_7_1_verification` contains **5 documents, 5 chunks,
768 dimensions**. Its fictional HR policy grants 24 vacation days; Database
policies describe NDMO-DQ-007 validation of `employee_records`, nightly MariaDB
backups, and leaving the database console; IT covers password resets. Every
strategy used the same five document IDs, candidate limit 20, final limit 2 and
cosine threshold -1, deliberately retaining unrelated candidates for inspection.
That experimental threshold is not a quality recommendation; the API default is
still 0.7. No retrieval algorithm accessed a different corpus during comparison.

Models: `nomic-embed-text`, generator `qwen2.5:3b`, CPU
`cross-encoder/ms-marco-MiniLM-L6-v2`. The model spelling in the request with
`L-6` was corrected after compatibility verification. Configured revision was
`main`; the local cache resolved to commit
`233902d25c440f23af6f7d6e94d2946bac0bee0a7`. For repeatable future runs, configure
that revision and warm that exact revision first. Torch threads=4, batch size=8,
combined pair limit=512 tokens, raw activation identity.

To reproduce, warm the model as documented in README, then:

```bash
cd python-ai-service
uv run --extra reranking python examples/verify_advanced_retrieval.py
QDRANT_CHUNK_COLLECTION=phase_4_7_1_verification uv run --extra reranking python examples/compare_retrieval.py --query 'NDMO-DQ-007 employee_records' --final-top-k 2
QDRANT_CHUNK_COLLECTION=phase_4_7_1_verification HF_HUB_OFFLINE=1 RERANKER_LOCAL_FILES_ONLY=true uv run --extra reranking python examples/compare_retrieval.py --query 'yearly holiday entitlement' --final-top-k 2
uv run python examples/rrf_demo.py
```

The verification script requires the cached model, upserts only its own named
fictional fixtures, retains the isolated collection for inspection, and overwrites
its JSON report. It also runs generation for the vacation question. It does not
start FastAPI or delete/recreate preexisting application collections. Inspect
this dedicated collection name before using the experiment in another environment.
These are standalone developer scripts, not authenticated user endpoints.

## Actual retrieval results

Scores below are shown on their native scales. Each row's latency is the preview's
actual total retrieval time, excluding context/prompt construction and generation.
`quality`, `hr`, `leave`, `backup`, `it` are the corresponding fixture filenames;
full deterministic chunk IDs and raw precision are in the JSON.

### NDMO-DQ-007 employee_records

| Strategy | Final chunks and scores | Retrieval ms | Load ms | Inference ms |
| --- | --- | ---: | ---: | ---: |
| semantic | quality.txt: 0.740556240; leave.txt: 0.579623800 | 79.401 | Unavailable | Unavailable |
| bm25 | quality.txt: 2.379741825; leave.txt: 0.852705828 | 28.767 | Unavailable | Unavailable |
| hybrid | quality.txt: 0.032786885; leave.txt: 0.032258065 | 44.189 | Unavailable | Unavailable |
| hybrid + reranking | quality.txt: 7.829273224; leave.txt: -6.921828270 | 4828.107 | 4704.138 | 84.315 |

### How many paid vacation days can employees take?

| Strategy | Final chunks and scores | Retrieval ms | Load ms | Inference ms |
| --- | --- | ---: | ---: | ---: |
| semantic | hr.txt: 0.838288070; quality.txt: 0.601591400 | 46.581 | Unavailable | Unavailable |
| bm25 | hr.txt: 6.203751860 | 2.535 | Unavailable | Unavailable |
| hybrid | hr.txt: 0.032786885; quality.txt: 0.016129032 | 106.643 | Unavailable | Unavailable |
| hybrid + reranking | hr.txt: 6.266730785; quality.txt: -11.286607742 | 176.443 | Unavailable | 143.153 |

### leave

| Strategy | Final chunks and scores | Retrieval ms | Load ms | Inference ms |
| --- | --- | ---: | ---: | ---: |
| semantic | hr.txt: 0.637540200; leave.txt: 0.630116000 | 87.610 | Unavailable | Unavailable |
| bm25 | leave.txt: 0.755587610; hr.txt: 0.545234351 | 0.696 | Unavailable | Unavailable |
| hybrid | leave.txt: 0.032522475; hr.txt: 0.032522475 | 41.421 | Unavailable | Unavailable |
| hybrid + reranking | hr.txt: -0.682991266; leave.txt: -4.421599388 | 125.707 | Unavailable | 85.718 |

### yearly holiday entitlement

| Strategy | Final chunks and scores | Retrieval ms | Load ms | Inference ms |
| --- | --- | ---: | ---: | ---: |
| semantic | hr.txt: 0.668069240; quality.txt: 0.557586800 | 227.592 | Unavailable | Unavailable |
| bm25 | No matches | 7.316 | Unavailable | Unavailable |
| hybrid | hr.txt: 0.016393443; quality.txt: 0.016129032 | 32.853 | Unavailable | Unavailable |
| hybrid + reranking | hr.txt: -9.052796364; it.txt: -11.349575043 | 4683.709 | 4572.043 | 79.093 |

For `NDMO-DQ-007 employee_records`, all strategies put the quality policy first.
Reranking kept that ordering and incurred cold-load and inference latency.
For `leave`, semantic ranked HR first and database-console leave second. BM25
ranked the database-console chunk first; hybrid tied the two on RRF
(0.032522474881), so deterministic chunk ID ordering put the database chunk first.
Reranking moved HR from rank 2 to 1 (raw logit -0.682991266), and database leave
from 1 to 2 (-4.421599388). HR intent favors semantic/reranked results; console
intent favors lexical/hybrid results. The one-word question is ambiguous.

BM25 returned **no hits** for `yearly holiday entitlement`; it cannot bridge those
words to the policy's “paid vacation” wording. Semantic/hybrid retrieved HR first.
The reranker retained HR first despite a negative raw score (-9.052796364), and
promoted unrelated IT from candidate rank 5 to final rank 2. That is no established
quality improvement. Clear vacation/identifier questions also gained no top-one
improvement from reranking. Hybrid and reranking can add latency and worse
secondary results. No labeled recall/precision or statistical significance is claimed.

### Actual answer generation and citations

Generation was performed independently of preview for the vacation question, once
per strategy, using the same question and five-document scope. All four responses
were `answered`, with: **“Employees receive 24 paid vacation days per year. [1]”**.
Source `[1]` was `phase471-hr`, preserving its original text and chunk metadata.

| Strategy | Actual generation ms |
| --- | ---: |
| semantic | 13270.859 |
| bm25 | 3018.335 |
| hybrid | 4119.789 |
| hybrid + reranking | 2816.956 |

The first generation included a cold/warming model penalty. These sequential
measurements are not a fair model speed benchmark; cache and scheduling differ.
Each answer's own retrieval/generation/provider token counts are in the raw JSON.
Preview timings above are from separate calls and must not be presented as the
answer call's timings. Preview itself never invoked the generator.

## Resources and preservation

Host: Intel Core i9-13900, 32 online logical CPUs, 15,594 MiB RAM reported by
`free -m`; reranker inference was explicitly CPU with four Torch threads. Original
three-question experiment wall time was 30,607.878 ms. Peak Python RSS measured
with `resource.getrusage(RUSAGE_SELF).ru_maxrss` was **564,384 KiB (551.16 MiB)**.
It excludes Ollama, Qdrant, MariaDB, Vite and other workers; no whole-stack peak RAM
claim is made. The host was already busy and using swap during later checks.
The paraphrase experiment was appended in a fresh process; its independent cold
load is recorded in that row, and it is **not** included in the original report's
wall time or peak RSS. The current reproduction script includes all four questions,
so its fresh aggregate timings will differ.

Before/after payload-plus-vector hashes matched for the three existing collections:

| Existing collection | Point count | Preserved SHA-256 |
| --- | ---: | --- |
| ai_knowledge_hub | 6 | `7976d210f30172b0b38eaf70a7f45c576c72cf20c73b5284c4aa277628745b89` |
| ai_knowledge_hub_chunks | 8 | `ed71d913db68905bc30f038ad7839aed6763ed3bec09c428f1f0e65eda94d952` |
| star_charts | 5 | `561240f81f7960611535c226bdb1e8c83cf036f06da4446eca8f77a195310cc5` |

The additive MariaDB migration preserved the pre-migration counts of one document,
30 messages and eight source records. Subsequent browser QA creates its own users
and messages, indexes a fixture, and verifies deletion of that fixture. Existing
application collections and records were not reset. Isolated native integration
collections are removed by their own fixtures, not by changing application data.

## Limits and remaining work

The local BM25 payload cache rebuilds from persistent Qdrant once per worker or
invalidation, then scans/tokenizes the authorized subset for each query. Shared
filesystem markers synchronize ordinary local workers; external Qdrant writes
require explicit invalidation/restart. Requests already running may see an older
snapshot. This is not a distributed transactional search engine.

Model loading consumes seconds on CPU; offline missing weights fail explicitly.
The cross-encoder truncates pairs at 512 model tokens, potentially losing useful
text. A small candidate pool can omit evidence permanently; a large pool increases
latency. An unmeasured/skipped metric remains null. Raw logits/BM25/RRF scores
cannot be compared numerically to cosine or thresholded as cosine.

No query rewriting, multi-query retrieval, context compression, formal evaluation
engine, LLM judge, tools, agents, LangChain/LangGraph or Redis was introduced.
MariaDB remains the Laravel application database; Qdrant remains vector storage.
