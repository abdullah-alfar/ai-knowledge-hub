# Phase 4.7.2 — verification

Verified on 2026-12-13 using native Qdrant, Ollama, MariaDB, Laravel and React.
Only query optimization and extractive context compression were added. The new
features are independently disabled by default. No migration, new AI model,
Docker service, Redis, evaluation engine or later-phase functionality was added.

## Automated checks

Automated provider fixtures are not evidence of model quality. The native
integrations and manual experiment below separately execute actual models.

| Check | Result |
| --- | --- |
| Python default suite | 306 passed, 3 opt-in native integrations skipped, one pypdf warning; 7.43 s |
| Explicit native Qdrant, processing and RAG integrations | 3 passed; 7.27 s |
| Laravel | 29 passed, 184 assertions; 10.98 s |
| Frontend unit tests | 13 passed across 4 files |
| Browser suite with native optimization enabled | 6 passed, 1 skipped; 1.7 min |
| Ruff lint/format, Pint, ESLint, Prettier, Composer validation | Passed |
| TypeScript and production build | Passed |

The build retains warnings about Zod comment annotations and the existing chart
bundle exceeding 500 kB. The separate outage browser test requires deliberately
unavailable QA services and was skipped; active services were not stopped.

New tests exercise strict schemas, protected identifiers and negations, injected
instructions, invalid generated queries, count limits, query/chunk deduplication,
batch embeddings, original-query fallback, provider errors/timeouts, per-query
ownership and metadata filters, RRF, reranking once with the original question,
exact source wording, protected context, compression fallback, source snapshots,
empty scopes, preview without answer generation, PHP persistence and React controls.
All earlier tests remain. A live browser run exposed mismatched accessible control
labels; these were corrected and the full browser suite passed afterwards.

Run checks from the repository root:

```bash
cd python-ai-service
uv sync --extra reranking
uv run pytest -q
RUN_QDRANT_INTEGRATION=1 RUN_RAG_INTEGRATION=1 uv run pytest -q tests/test_qdrant_integration.py tests/test_processing_integration.py tests/test_rag_integration.py
uv run ruff check .
uv run ruff format --check .
cd ../laravel-backend
php artisan test
vendor/bin/pint --test
composer validate --no-check-publish
cd ../frontend
pnpm test
pnpm lint
pnpm exec prettier --check src tests
pnpm exec tsc -b
pnpm build
RUN_OPTIMIZATION_INTEGRATION=1 DASHBOARD_URL=http://127.0.0.1:5174 pnpm test:e2e
```

The browser command requires the native stack, queue worker and Vite on 5174.
Start Vite with `LARAVEL_API_URL=http://127.0.0.1:8003 pnpm dev --port 5174`
when Laravel runs on 8003. This explicit setting avoids a stale local proxy URL.
Use the matching internal service key in Python and Laravel, never in frontend
variables. No credentials are included in the evidence.

## Native web workflow

[Raw native web evidence](verification/phase_4_7_2_web.json) records an actual
register/upload/index/preview/generate/reload workflow. The fictional policy has
24 paid vacation days and a 10-working-day notice requirement. Its 768-dimensional
chunk was retrieved through three scoped hybrid searches, deduplicated and kept
intact by compression because of its protected numeric constraints.

Preview made one optimization call and zero answer calls: 4739.572 ms total,
4643.245 ms optimization and 55.411 ms for one batch of three query embeddings.
Its top cosine similarity was 0.839609. The separately generated answer took
7877.869 ms, including 3462.611 ms answer generation, and reported 472 input /
25 output answer tokens. Preview and generation are distinct executions; their
generated queries and scores can differ. The evidence includes actual optimizer
usage, RRF scores and per-query rankings rather than treating RRF as cosine.
The actual answer was: “Employees receive 24 paid vacation days annually. [1]”

The test verifies that all nested retrieval documents belong to the authenticated
user, the final prompt uses the original question, assistant metrics/inspection
survive MariaDB persistence, and source snapshots retain the exact original text.
The existing full dashboard journey also passed. Unit tests separately reject
foreign document IDs hidden in per-query results, compression or nested metrics.

A read-only row-hash snapshot taken during this continuation, before the final
native answer, was compared afterwards. All snapshotted rows were unchanged:
20 users, 4 documents, 30 conversations, 42 messages and 14 message sources.
The native answer added one conversation, two messages and one source snapshot.
This snapshot covers that verification interval, not the entire development
history. Browser QA creates isolated fictional users/documents; no application
reset or production database migration was performed.

## Manual model comparison

[Raw comparison evidence](verification/phase_4_7_2.json) contains the seven requested
question categories across five modes: baseline, rewriting, multi-query,
compression and all three. It records complete requests, effective queries,
per-query candidates/ranks, cosine/BM25/RRF scores, original and selected contexts,
removed sentences, final prompts, answers/citations, actual provider usage and
measured timings. This is a small manual educational experiment, not a benchmark
or an LLM-as-a-judge evaluation.

Reproduce without FastAPI:

```bash
cd python-ai-service
uv run python examples/verify_query_optimization.py
uv run python examples/compare_query_optimization.py --collection phase_4_7_2_verification --query 'yearly holiday entitlement' --generate
uv run python examples/rewrite_query.py --collection phase_4_7_2_verification --query 'What does NDMO-DQ-007 require?'
uv run python examples/multi_query_search.py --collection phase_4_7_2_verification --query 'How are employee_records checked for duplicates?'
uv run python examples/compress_context.py --collection phase_4_7_2_verification --query 'How are vacation requests submitted?'
```

The script upserts only its own named fictional fixtures in
`phase_4_7_2_verification` and overwrites its report. It retains that collection for
inspection. Other collection payload/vector hashes are compared before/after.
Inspect this dedicated collection name before running elsewhere. Standalone
developer examples have direct database access and are not user-facing endpoints.

All modes share six fictional documents/chunks, hybrid retrieval, candidate limit
20, final limit 3, cosine threshold -1 and disabled reranking. The low experimental
threshold deliberately exposes unrelated results; it is not a recommendation.
Models are existing `nomic-embed-text` and `qwen2.5:3b`. No new model was installed.
Compression uses threshold 0.35, target ratio 0.6 and minimum two sentences.

## Interpretation and limits

Optimization adds up to one LLM request; rewriting and alternatives share that
request. Query embeddings are batched and reused during retrieval. Sentence
embeddings add work only for eligible chunks; protected chunks remain intact.
Only multi-query vectors available for the original question are reused by
compression; ordinary single-query retrieval may require another query embedding.
Collection compatibility probes are counted separately in raw retrieval metrics.

Ollama input/output usage is actual provider-reported usage. Compression token
savings use the existing conservative UTF-8-byte budgeting estimate, not tokenizer
counts. Reported compression ratios therefore do not predict model-token savings.
Timing is measured on this machine, with cache/model warm-up and generation
variation; sequential runs are not controlled performance comparisons.

Lexical query validation cannot prove intent equivalence. It can reject useful
synonyms or accept wording that changes meaning. Exact source extraction cannot
invent words, but it can omit needed evidence. The additional aggressive
compression pair deliberately asks about multiple facts and selects very few
sentences; inspect its removed sentences and final answer before enabling such
settings. Source snapshots always retain originals for review. These limitations
are why all three features remain opt-in and their fallbacks/removals are visible.

## Measured comparison results

All 35 comparison calls and two compression tradeoff calls completed. The dedicated collection contains **6 documents / 6 chunks / 768 dimensions**. End-to-end experiment wall time, including indexing and preservation snapshots, was **284.238 s**. Before/after vector-and-payload hashes matched for both other collections: `ai_knowledge_hub` (6 points) and `ai_knowledge_hub_chunks` (25 points). No existing point was replaced or removed by this experiment.

Document names below omit the `phase472-` prefix. Rank order comes from final RRF; its scores are fusion scores, not cosine similarities. The cosine column is the vector score attached to the first final hit (not necessarily the largest score across queries). `Saved` is the UTF-8-byte estimate described above. `Insufficient` is the application/model insufficient-context outcome, not a failed HTTP request. Timings include actual answer generation.

| Question category | Mode | Final document order | First cosine | First RRF | Total ms | Optimization | Answer | Saved estimate |
| --- | --- | --- | ---: | ---: | ---: | --- | --- | ---: |
| synonyms | baseline | overview, hr, quality | 0.681791 | 0.032787 | 6466.027 | disabled | Answered | 0 |
| synonyms | rewrite | overview, hr, leave | 0.734007 | 0.016393 | 7562.269 | completed | Answered | 0 |
| synonyms | multi | overview, hr, quality | 0.714093 | 0.048916 | 8725.510 | completed | Answered | 0 |
| synonyms | compress | overview, hr, quality | 0.681791 | 0.032787 | 5222.077 | disabled | Answered | 69 |
| synonyms | all | overview, hr, quality | 0.684414 | 0.049180 | 9048.424 | completed | Answered | 69 |
| ambiguous | baseline | leave, hr, overview | 0.630116 | 0.032266 | 5483.730 | disabled | Insufficient | 0 |
| ambiguous | rewrite | leave, hr, overview | 0.630116 | 0.032266 | 5068.812 | failed | Insufficient | 0 |
| ambiguous | multi | leave, hr, overview | 0.630116 | 0.032266 | 4757.108 | partial | Insufficient | 0 |
| ambiguous | compress | leave, hr, overview | 0.630116 | 0.032266 | 2739.866 | disabled | Insufficient | 86 |
| ambiguous | all | leave, hr, overview | 0.630116 | 0.032266 | 5117.355 | failed | Insufficient | 86 |
| identifier | baseline | quality, backup, leave | 0.635658 | 0.032787 | 7074.944 | disabled | Answered | 0 |
| identifier | rewrite | quality, backup, leave | 0.629197 | 0.016393 | 10728.913 | completed | Answered | 0 |
| identifier | multi | quality, backup, leave | 0.610049 | 0.032787 | 12411.715 | completed | Answered | 0 |
| identifier | compress | quality, backup, leave | 0.635658 | 0.032787 | 5003.128 | disabled | Answered | 0 |
| identifier | all | quality, backup, leave | 0.610049 | 0.049180 | 10392.296 | completed | Answered | 0 |
| table | baseline | quality, leave, it | 0.800514 | 0.032787 | 5431.882 | disabled | Insufficient | 0 |
| table | rewrite | quality, leave, it | 0.800514 | 0.032787 | 5944.804 | failed | Insufficient | 0 |
| table | multi | quality, leave, it | 0.765965 | 0.032787 | 9814.193 | completed | Insufficient | 0 |
| table | compress | quality, leave, it | 0.800514 | 0.032787 | 2793.316 | disabled | Insufficient | 0 |
| table | all | quality, leave, it | 0.800514 | 0.032787 | 7561.371 | failed | Insufficient | 0 |
| multi-part | baseline | hr, overview, leave | 0.793059 | 0.032787 | 7006.719 | disabled | Answered | 0 |
| multi-part | rewrite | hr, overview, leave | 0.780461 | 0.016393 | 13419.856 | completed | Answered | 0 |
| multi-part | multi | hr, overview, quality | 0.771665 | 0.032787 | 11946.688 | completed | Answered | 0 |
| multi-part | compress | hr, overview, leave | 0.793059 | 0.032787 | 6649.419 | disabled | Answered | 91 |
| multi-part | all | hr, overview, quality | 0.771665 | 0.049180 | 13511.968 | completed | Answered | 91 |
| unrelated | baseline | quality, backup, leave | 0.531230 | 0.016393 | 5629.383 | disabled | Insufficient | 0 |
| unrelated | rewrite | quality, overview, leave | 0.530416 | 0.016393 | 10200.652 | completed | Insufficient | 0 |
| unrelated | multi | quality, backup, leave | 0.531230 | 0.016393 | 10302.866 | completed | Insufficient | 0 |
| unrelated | compress | quality, backup, leave | 0.531230 | 0.016393 | 3749.101 | disabled | Insufficient | 0 |
| unrelated | all | quality, backup, leave | 0.479942 | 0.048660 | 11405.924 | completed | Insufficient | 0 |
| unanswered | baseline | leave, hr, overview | 0.524171 | 0.032266 | 6565.078 | disabled | Insufficient | 0 |
| unanswered | rewrite | leave, hr, overview | 0.541761 | 0.016393 | 9509.427 | completed | Insufficient | 0 |
| unanswered | multi | leave, overview, hr | 0.540353 | 0.048916 | 11590.647 | completed | Insufficient | 0 |
| unanswered | compress | leave, hr, overview | 0.524171 | 0.032266 | 3498.955 | disabled | Insufficient | 91 |
| unanswered | all | leave, hr, overview | 0.524946 | 0.048412 | 10463.294 | completed | Insufficient | 91 |

Observed outcomes:

- For `yearly holiday entitlement`, rewriting accepted `annual leave entitlement`; overview remained first and HR second. All features used one optimization request (169 input / 34 output tokens; 3054.432 ms optimizer stage), not separate rewrite and alternative-generation calls. The first result cosine changed from 0.681791 in baseline to 0.684414 with all features; RRF changed because more query rankings participated. This is not an accuracy comparison.
- For ambiguous `leave`, rewriting/all fell back with `query lost all original topic anchors`; multi-query reported a partial fallback. For the table-name question, rewriting/all rejected a changed protected identifier. Fallbacks retained the original question and completed retrieval.
- Identifier rewrites such as `What does NDMO-DQ-007 contain?` passed lexical checks but broadened the wording of `require`. The accepted parental-leave rewrite changed “benefits” to “types”. These examples demonstrate the limits of lexical intent checks even when technical identifiers survive.
- Rankings did worsen: for the unsupported parental-leave question, multi-query moved the HR chunk from second to third behind the general overview, while the irrelevant database-console `leave` chunk stayed first. Extra queries did not resolve the ambiguity.
- The duplicate-record question returned `insufficient_context` in every mode even though the quality chunk was first and contains relevant policy instructions. Inspect its generated output and prompt in the raw evidence; the existing small-model answer stage did not consistently use relevant retrieved evidence.
- Coral-reef and parental-leave questions remained insufficient in all five modes. Citation markers can still appear in an insufficient-context explanation; this does not make the retrieved policies relevant.
- Compression preserved protected numeric/technical policy chunks. Where it ran on the plain overview, ordinary modes saved 69–91 estimated bytes. Selecting the garden sentence over other prose in one run shows that embedding relevance is imperfect. Optimized modes generally added latency; these sequential observations do not establish speed gains.

### Demonstrated loss of useful context

The additional pair asked: “How are vacation requests submitted and what do the cafeteria and library offer?” Only the overview document was allowed. Compression used threshold -1, ratio 0.2 and minimum one sentence, selecting two of six sentences.

| Mode | Total ms | Actual answer input / output tokens | Outcome |
| --- | ---: | ---: | --- |
| Baseline | 4522.574 | 451 / 39 | answered |
| Aggressive compression | 3840.208 | 424 / 35 | insufficient_context |

Baseline answered: “Vacation requests are submitted through the staff portal, and the cafeteria serves seasonal fruit, while the library offers travel books. [1]”

Compression kept exactly:

```text
Vacation requests reach the people team through the staff portal. The library offers travel books.
```

It removed the requested cafeteria fact, “The cafeteria serves seasonal fruit.” The compressed run returned insufficient context, including an overly broad claim that vacation-request/library information was absent even though those two sentences remained. Compression took 170.719 ms and embedded seven texts in one batch (six sentences plus the original question); it reduced estimated source size from 288 to 98 UTF-8 bytes. Actual answer input usage fell from 451 to 424 tokens, a separate provider measurement. This run demonstrates a real quality regression rather than a fabricated improvement. The original source and all removed sentences remain in inspection and Qdrant.
