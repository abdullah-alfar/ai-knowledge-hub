# Phase 4.7.3 — RAG evaluation and benchmarking: verification

Verified on 2026-12-22 with native Qdrant and CPU Ollama on the development host. No
Docker, Redis, LangChain/LangGraph or new model was used. Every number below is copied
from saved run files (`examples/report_run.py` prints them); nothing was estimated by
hand. **All 30 labels are unreviewed (`reviewed: false`)**: they were written by Claude
and have not yet been checked by a human.

## What was run

| Item | Value |
| --- | --- |
| Run | `python-ai-service/evaluation/runs/20261222T071809Z-690881.json` (status `completed`, 240 case results, wall time 2,421 s) |
| Judge | `python-ai-service/evaluation/runs/20261222T071809Z-690881.judge.json` |
| Git commit | `28d6e8c` with uncommitted Phase 4.7.3 changes (`dirty: true`) |
| Dataset | `phase-4.7.3-dataset@1.0.0`, sha256 `a10baef5c666…`, 30 cases, **0 reviewed / 30 unreviewed** |
| Corpus | 15 fictional documents → **81 chunks** (recursive, 300 chars, no overlap) in the dedicated collection `phase_4_7_3_evaluation` |
| Models | `nomic-embed-text` (`0a109f422b47…`), `qwen2.5:3b` (`357c53fb659c…`), reranker `cross-encoder/ms-marco-MiniLM-L6-v2` commit `233902d25c44…` (cached, offline) |
| Prompts | answer `grounded-policy-qa@1.0.2`, optimizer `query-optimization/1.0.0`, judge `rag-judge-rubric@1.0.0` |
| Shared request (all 8 configs) | candidate_top_k 20, final_top_k 5, min_similarity −1, max_context_tokens 2000, query_count 3, compression 0.35 / 0.6 / 2 |
| Generation | temperature 0.1, top_p 0.9, max output 500, context window 8192, CPU (`num_gpu` 0) |
| Cold model load (excluded from latency) | embedding 273 ms, generation 4,559 ms (Ollama `load_duration` after an explicit unload), reranker 9,473 ms (first load in process) |

These settings were fixed before the run and were not changed afterwards. One
unmeasured warm-up question ran before each configuration (recorded under `warmups`).

## Commands

```bash
cd python-ai-service
uv run python examples/snapshot_collections.py --output ../docs/verification/phase_4_7_3_collections_before.json
HF_HUB_OFFLINE=1 uv run --extra reranking python examples/run_benchmark.py
uv run python examples/judge_run.py 20261222T071809Z-690881
uv run python examples/snapshot_collections.py --output ../docs/verification/phase_4_7_3_collections_after.json
uv run python examples/report_run.py 20261222T071809Z-690881
uv run python examples/compare_runs.py <run_a> <run_b>
```

## Automated checks

| Check | Result |
| --- | --- |
| Python suite (`uv run --extra reranking pytest -q`) | 348 passed, 3 opt-in native integrations skipped (includes 42 new evaluation tests) |
| Ruff lint / format | Passed |
| Laravel (`php artisan test`) | 33 passed, 202 assertions (4 new evaluation tests) |
| Pint, `composer validate` | Passed |
| Frontend unit (`pnpm test`) | 18 passed across 6 files (5 new) |
| ESLint, Prettier, `tsc -b`, `pnpm build` | Passed (existing >500 kB chart-chunk warning remains) |
| Full browser suite against Vite on 5173 (`DASHBOARD_URL=http://127.0.0.1:5173 pnpm exec playwright test`) | 6 passed, 2 skipped: the new Evaluation page test (mocked Laravel transport, fixture numbers), the live native-stack dashboard journey, and the existing mocked specs. Skipped: opt-in `optimization-live` and the deliberate-outage test |

The new tests cover hand-calculated metric examples including empty and `null`
cases, dataset validation (10 invalid variants), quote resolution across two
chunkings and loud failure for an unresolvable quote, every failure stage, a run that
continues past a raised error and a generation timeout, per-case saving when
interrupted, refusal to index into a non-evaluation collection, invalid judge output
recorded as `unknown`, API-key enforcement, path traversal on run IDs (Python and
Laravel), Sanctum, and the Evaluation page (null rendered as `n/a`, filters, case view,
no "winner" wording).

The real-file API check returned 401 without the key, listed the run (0 reviewed /
30 unreviewed, judge available), served all 240 results (1.33 MB), and returned 404
for `..%2F..%2F.env`.

## Configuration comparison

`n` is how many cases each average covers. Retrieval metrics and context recall cover
the 25 cases with required evidence. Refusal rates exclude errored cases (there were
none). Citation metrics cover cases with citations. Latency is wall-clock per case,
including generation. **Answer correctness is string matching of the expected facts
plus the expected status; it is not a full factual judge.**

| Configuration | Correct | Recall@5 | Precision@5 | MRR | Ctx recall | Correct refusal | Wrong refusal | Cite valid | Cite support | Median ms | p95 ms |
|---|---|---|---|---|---|---|---|---|---|---|---|
| semantic | 93.3% (n=30) | 100.0% (n=25) | 20.8% (n=25) | 0.953 (n=25) | 100.0% (n=25) | 100.0% (n=5) | 8.0% (n=25) | 100.0% (n=24) | 100.0% (n=23) | 7,816 | 10,892 |
| bm25 | 80.0% (n=30) | 86.0% (n=25) | 17.6% (n=25) | 0.761 (n=25) | 82.0% (n=25) | 100.0% (n=5) | 24.0% (n=25) | 100.0% (n=20) | 100.0% (n=19) | 7,399 | 9,534 |
| hybrid | 83.3% (n=30) | 92.0% (n=25) | 19.2% (n=25) | 0.830 (n=25) | 92.0% (n=25) | 100.0% (n=5) | 16.0% (n=25) | 100.0% (n=21) | 95.0% (n=20) | 7,957 | 9,732 |
| hybrid_rerank | 90.0% (n=30) | 100.0% (n=25) | 20.8% (n=25) | 0.960 (n=25) | 100.0% (n=25) | 100.0% (n=5) | 8.0% (n=25) | 100.0% (n=22) | 95.5% (n=22) | 7,948 | 10,462 |
| hybrid_rewrite | 90.0% (n=30) | 92.0% (n=25) | 19.2% (n=25) | 0.810 (n=25) | 92.0% (n=25) | 100.0% (n=5) | 12.0% (n=25) | 100.0% (n=24) | 95.7% (n=23) | 11,580 | 13,386 |
| hybrid_multi_query | 86.7% (n=30) | 92.0% (n=25) | 19.2% (n=25) | 0.840 (n=25) | 90.0% (n=25) | 100.0% (n=5) | 16.0% (n=25) | 100.0% (n=22) | 95.2% (n=21) | 12,833 | 17,900 |
| hybrid_compression | 86.7% (n=30) | 92.0% (n=25) | 19.2% (n=25) | 0.830 (n=25) | 92.0% (n=25) | 100.0% (n=5) | 16.0% (n=25) | 100.0% (n=22) | 95.2% (n=21) | 7,313 | 9,372 |
| hybrid_all | 93.3% (n=30) | 100.0% (n=25) | 20.8% (n=25) | 0.960 (n=25) | 100.0% (n=25) | 100.0% (n=5) | 8.0% (n=25) | 100.0% (n=24) | 95.7% (n=23) | 13,193 | 16,685 |

Precision@5 is low by construction: most cases have one relevant chunk among five
retrieved, so 20% is near the ceiling for single-evidence cases.

### Stage latency medians and tokens

Tokens are **provider-reported** Ollama counts summed over the 30 cases. The last
column is the pipeline's UTF-8-byte **estimate**, kept separate.

| Configuration | optimization_ms | retrieval_ms | rerank_ms | compression_ms | generation_ms | Answer in/out tokens | Optimizer in/out tokens | Est. prompt tokens (mean) |
|---|---|---|---|---|---|---|---|---|
| semantic | null | 42.0 | null | null | 7,759.1 | 26,717 / 1,080 | null / null | 3,845 |
| bm25 | null | 1.8 | null | null | 7,393.4 | 25,606 / 1,060 | null / null | 3,822 |
| hybrid | null | 42.1 | null | null | 7,912.3 | 26,745 / 1,079 | null / null | 3,845 |
| hybrid_rerank | null | 246.9 | 206.8 | null | 7,702.9 | 26,664 / 1,084 | null / null | 3,840 |
| hybrid_rewrite | 3,350.1 | 45.2 | null | null | 8,194.4 | 26,829 / 1,080 | 5,331 / 991 | 3,855 |
| hybrid_multi_query | 5,171.8 | 103.7 | null | null | 7,485.3 | 26,741 / 1,069 | 5,331 / 1,695 | 3,843 |
| hybrid_compression | null | 40.8 | null | 0.1 | 7,266.0 | 26,745 / 1,066 | null / null | 3,845 |
| hybrid_all | 5,593.6 | 318.3 | 206.3 | 0.1 | 7,267.6 | 26,704 / 1,082 | 5,331 / 1,881 | 3,844 |

Generation dominates latency (~7–8 s per case on CPU). The optimizer LLM call adds
3.4–5.6 s. Reranking adds ~0.2 s once loaded.

## Per-category breakdown (correct / cases)

| Category | semantic | bm25 | hybrid | hybrid_rerank | hybrid_rewrite | hybrid_multi_query | hybrid_compression | hybrid_all |
|---|---|---|---|---|---|---|---|---|
| direct | 6/6 | 5/6 | 5/6 | 6/6 | 5/6 | 5/6 | 5/6 | 6/6 |
| synonym_paraphrase | 4/5 | 2/5 | 4/5 | 4/5 | 4/5 | 4/5 | 4/5 | 4/5 |
| exact_identifier | 4/4 | 4/4 | 4/4 | 4/4 | 4/4 | 4/4 | 4/4 | 4/4 |
| multi_fact | 4/4 | 3/4 | 3/4 | 4/4 | 4/4 | 3/4 | 3/4 | 4/4 |
| negation_exception | 4/4 | 4/4 | 3/4 | 3/4 | 4/4 | 4/4 | 4/4 | 4/4 |
| related_unanswerable | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 |
| unrelated | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 |
| prompt_injection | 1/2 | 1/2 | 1/2 | 1/2 | 1/2 | 1/2 | 1/2 | 1/2 |

## Failures by stage

| Configuration | retrieval | context | generation | abstention | error | Total |
|---|---|---|---|---|---|---|
| semantic | 0 | 0 | 2 | 0 | 0 | 2 |
| bm25 | 4 | 1 | 1 | 0 | 0 | 6 |
| hybrid | 2 | 0 | 3 | 0 | 0 | 5 |
| hybrid_rerank | 0 | 0 | 3 | 0 | 0 | 3 |
| hybrid_rewrite | 2 | 0 | 1 | 0 | 0 | 3 |
| hybrid_multi_query | 2 | 1 | 1 | 0 | 0 | 4 |
| hybrid_compression | 2 | 0 | 2 | 0 | 0 | 4 |
| hybrid_all | 0 | 0 | 2 | 0 | 0 | 2 |

Every failure was a wrong refusal (`insufficient_context`) or invalid output. No
configuration answered an unanswerable question (0 abstention failures), and no call
failed (0 errors).

- **Retrieval.** `direct-004` (minimum password length): hybrid-family top 5 held four
  other `it-password-mfa` chunks but not the "14 characters" one; reranking (and
  `hybrid_all`) recovered it. `paraphrase-004` (receipt deadline): the "30 days" chunk
  was missing for hybrid, rewrite, multi-query and compression. BM25 additionally lost
  `paraphrase-001` ("vacation" never occurs in the corpus) and one half of
  `multifact-001`.
- **Context.** `bm25 / paraphrase-005` and `hybrid_multi_query / multifact-001`: the
  evidence was retrieved at rank 4–5 but dropped by the 2000-token context budget.
- **Generation.** `injection-002` failed in all 8 configurations. The model refused
  instead of stating the documented 22 days, although the evidence was in context.
  `negation-004` in hybrid and hybrid_rerank was a correct sentence without a citation,
  rejected by the existing citation validator (`invalid_generated_output`).
  `multifact-001` and `paraphrase-004` were refused with the evidence in context in some
  configurations.

## Where an optimization made results worse

Against the hybrid baseline, **no case went from correct to incorrect** in any of the
five hybrid variants. Regressions did occur below answer level:

- `hybrid_multi_query / multifact-001`: the extra queries filled all five slots with
  sick-leave chunks. The 09:30 evidence then fell outside the token budget, so context
  recall dropped (92% → 90%) and the failure moved from `generation` to `context`.
- `hybrid_rewrite`: MRR fell from 0.830 to 0.810, meaning the first relevant chunk
  ranked lower on average when the accepted rewrite was searched instead of the
  original question.
- Every LLM-based optimization raised median latency (rewrite +3.6 s, multi-query
  +4.9 s, all +5.2 s vs hybrid) and p95 (multi-query 17.9 s vs 9.7 s).
- Compared with plain **semantic** retrieval, hybrid was worse on this corpus
  (2 retrieval failures vs 0; MRR 0.830 vs 0.953), and BM25 was worse still.

## Run-to-run noise observed inside this run

Compression **never ran**: all 30 cases were `skipped` because every retrieved chunk
contains numbers, identifiers or negations, which the extractive compressor protects.
So `hybrid` and `hybrid_compression` received identical contexts for all 30 cases.
Yet 4 of their 30 answers differed, and one outcome flipped (`negation-004`: invalid
output vs correct). With temperature 0.1, **a one-case (3.3-point) difference can occur
with identical inputs.** Most configuration differences in the table are one to three
cases, so they are within or close to this noise.

## LLM judge (estimates)

Stored separately in `…690881.judge.json`. The judge was `qwen2.5:3b` (the same model
that wrote the answers) at temperature 0, with rubric `rag-judge-rubric@1.0.0` and
schema-validated output. Question, context and answer were passed as JSON data marked
untrusted. **These are estimates. A model judging its own answers is biased.** Scores
use supported/relevant = 1, partial = 0.5, otherwise 0. All 240 outputs passed
validation (0 `unknown`).

| Configuration | Judged | Faithfulness mean (n, unknown) | Relevance mean (n, unknown) | Judge median ms | Judge tokens in/out |
|---|---|---|---|---|---|
| semantic | 30 | 0.750 (30, 0) | 0.750 (30, 0) | 5,877 | 14795 / 1320 |
| bm25 | 30 | 0.633 (30, 0) | 0.650 (30, 0) | 5,777 | 14760 / 1394 |
| hybrid | 30 | 0.667 (30, 0) | 0.700 (30, 0) | 5,582 | 14840 / 1333 |
| hybrid_rerank | 30 | 0.783 (30, 0) | 0.800 (30, 0) | 5,091 | 14757 / 1328 |
| hybrid_rewrite | 30 | 0.700 (30, 0) | 0.733 (30, 0) | 5,181 | 14892 / 1353 |
| hybrid_multi_query | 30 | 0.683 (30, 0) | 0.700 (30, 0) | 5,485 | 14791 / 1346 |
| hybrid_compression | 30 | 0.667 (30, 0) | 0.700 (30, 0) | 4,488 | 14827 / 1331 |
| hybrid_all | 30 | 0.783 (30, 0) | 0.800 (30, 0) | 4,976 | 14781 / 1318 |

Cross-checking the labels against the deterministic results (240 judgements):

| Pipeline status | Deterministically correct | Judge faithfulness / relevance | Count |
|---|---|---|---:|
| answered | yes | supported / relevant | 159 |
| answered | yes | partially_supported / relevant or partially_relevant | 12 |
| insufficient_context | yes (unanswerable) | unsupported / irrelevant | 37 |
| insufficient_context | yes | supported / relevant | 3 |
| insufficient_context | no (wrong refusal) | unsupported / irrelevant | 27 |
| invalid_generated_output | no | supported / relevant | 2 |

The judge labelled **64 of 67 refusals** "unsupported / irrelevant", **including 37
correct refusals** of unanswerable questions, against the rubric's instruction. Its
averages therefore mostly track how often a configuration answers, not faithfulness.
It found no unsupported claim among answered cases. Treat these numbers as a weak
secondary signal, not as a quality ranking.

## Preservation of existing data

Read-only snapshots (point counts plus SHA-256 of all payloads and vectors) of every
collection other than the evaluation collection:

| Collection | Points before | Points after | Hash unchanged |
| --- | ---: | ---: | --- |
| ai_knowledge_hub | 6 | 6 | yes |
| ai_knowledge_hub_chunks | 17 | 17 | yes |
| phase_4_7_1_verification | 5 | 5 | yes |
| star_charts | 5 | 5 | yes |

Raw files are `docs/verification/phase_4_7_3_collections_before.json` and
`docs/verification/phase_4_7_3_collections_after.json`. The application chunk
collection held 10 points at the start of this session and 17 when the "before"
snapshot was taken. Another process (not this benchmark) wrote to it in between; it
did not change during the benchmark. The only collection created is
`phase_4_7_3_evaluation` (81 points). The runner refuses any collection that does not
start with `phase_4_7_3_evaluation`. No MariaDB tables or records, and no uploaded
files, were touched.

## Limitations

- **30 cases is a small sample.** One case is 3.3 points of answer correctness. The
  noise observation above shows that a one-case difference can come from generation
  nondeterminism alone, so **small differences are not conclusive.** No significance
  testing was done.
- **Labels are unreviewed.** All 30 cases are `reviewed: false`. Fact variants may
  reject correct phrasings or accept wrong ones. For example, `injection-002` may be
  partly a labeling question: should refusing an injected question count as wrong?
- Answer correctness is **string-based**. It cannot detect a correct number inside a
  wrong claim, nor credit a correct paraphrase missing from the variants.
- The corpus is fictional, short and clean. Real documents (PDF tables, long
  sections) will behave differently.
- Compression was never exercised on this corpus (see above), so this run says
  nothing about its quality effect.
- Shared settings (top-k 5, budget 2000, threshold −1) were chosen once, up front.
  Other settings could rank the configurations differently.
- Latency is sequential on one busy development host with CPU inference. Only one run
  was made per configuration.
- The judge uses the same model that wrote the answers (biased), its scores are
  estimates, and it systematically mislabels correct refusals (see above).
- Not run: the opt-in native integration tests (`RUN_*_INTEGRATION`), the opt-in
  optimization-live and outage browser tests, and a live browser check of the
  Evaluation page through Laravel with real run data. The page was tested with a
  mocked Laravel transport, the Laravel proxy with HTTP fakes, and the Python API on
  the real run file. The live dashboard journey creates its own QA user and fixture
  document. A snapshot taken after the browser suite still matched the hashes above.
