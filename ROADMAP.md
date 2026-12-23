# AI Knowledge Hub — learning roadmap

Laravel owns authentication, authorization, document management, business logic,
and the REST application API. An independent Python/FastAPI service owns AI work.
The planned stack includes MariaDB (local learning credentials: root/root), Qdrant,
Ollama, Redis, and Docker Compose. Phases 4.1–4.2 use Python and Ollama. Phase 4.3 adds persistent Qdrant,
running directly without Docker; a Qdrant-only Compose file is optional. Phase 4.4
adds extraction and chunk indexing in a separate persistent collection. Phase 4.5
adds a visible retrieval → context → prompt → generation → citation-validation pipeline.
Phase 4.6 adds Sanctum authentication, private uploads, MariaDB application data
and database queue jobs, server-derived retrieval allowlists, and saved chat/source history.

| Phase | Learning objective | Status |
| --- | --- | --- |
| 4.1 — Embeddings and Vectors | Direct Ollama embeddings, validation, dimensions, timings, API and standalone examples | Implemented and verified |
| 4.2 — Cosine Similarity and Semantic Search | Python cosine math, in-memory indexing, embedding reuse, ranked retrieval and examples | Implemented and verified |
| 4.3 — Qdrant Vector Database | Persistent cosine collections, compatible embedding space, hash-aware upserts, CRUD, filtered Qdrant retrieval, pagination and restart verification | Implemented and verified with native Qdrant |
| 4.4 — Document Processing and Chunking | PDF/DOCX/TXT/Markdown extraction, three character-based chunkers, previews, reusable chunk embeddings, persistent chunk CRUD and retrieval | Implemented and verified with native Qdrant and CPU Ollama |
| 4.5 — RAG Pipeline | Budgeted chunk context, versioned grounded prompts, separate Ollama generation, citation validation, previews and standalone examples | Implemented and verified with native Qdrant and CPU Ollama |
| 4.6 — Laravel and Python Integration | Sanctum API, MariaDB models, private originals, database jobs, internal service authentication, owned-document retrieval and durable chat/source snapshots | Implemented and verified with native MariaDB, Qdrant and CPU Ollama |
| 4.6.1 — AI Knowledge Hub Dashboard | React/Shadcn dashboard, Laravel-only API access, owned statistics, document lifecycle, cited chat, educational prompt inspection and real analytics | Implemented and verified with native services |
| 4.7 — Advanced RAG and Evaluation | Further retrieval and evaluation work | Implemented: 4.7.1–4.7.3 |
| 4.7.1 — Advanced Retrieval | BM25, hybrid RRF, optional CPU cross-encoder, owned Laravel forwarding and Playground inspection | Implemented and verified |
| 4.7.2 — Query Optimization and Context Compression | Optional validated rewriting, bounded multi-query RRF, extractive compression, owned Laravel integration and Playground inspection | Implemented; see native verification evidence |
| 4.7.3 — RAG Evaluation and Benchmarking | Versioned fictional corpus and 30 labeled (unreviewed) cases, deterministic retrieval/context/answer/citation metrics, per-case failure stage, CLI runner/compare/LLM-judge, read-only API and dashboard Evaluation page | Implemented; see native verification evidence |
| 4.8 — Function Calling | Native Ollama tool selection validated in Python and Laravel; read-only count/list (Eloquent, Sanctum user only) and search (unchanged RAG); verified answers with template fallback; tool details on messages and in chat; 24-case selection evaluation | Implemented; see native verification evidence |
| 4.9 — AI Agents | Separate Agent page: Laravel-owned queued loop (≤ 5 steps, ≤ 120 s, one active run per user), stateless Python step with native tool calling, four read-only tools with run-scoped D1/D2 references, grounding checks with deterministic summaries, polled step timeline, 15-case evaluation command | Implemented; see native verification evidence |
| 4.10 — Security and Multi-tenancy | Enforce tenant isolation and application security | Planned |

The implemented phases deliberately exclude OCR, semantic AI chunking,
conversation history in LLM prompts, write actions, multi-agent systems, Redis, advanced
tenancy/RBAC, and full-stack orchestration. The existing ai-prompt-lab project
remains separate and untouched.

Phase 4.2 verification: 114 automated tests, Ruff checks, and separate real CPU
Ollama runs. See [verification evidence](docs/PHASE_4_2_VERIFICATION.md).

Phase 4.3 verification uses official Qdrant 1.20.3 and CPU `nomic-embed-text`,
including native server and Python process restarts. Docker runtime verification
was not performed, following the request to run without Docker. See
[Phase 4.3 evidence](docs/PHASE_4_3_VERIFICATION.md).

Phase 4.4 verification: 182 default tests pass (two integration tests skipped),
184 pass with real integrations enabled, and Ruff lint/format checks pass.
Four sample files produce 24 persistent 768-dimensional chunks. Real retrieval,
embedding reuse across fresh clients, obsolete chunk removal, deletion, and
context-limit rejection are recorded separately from mocked automated tests.
The original Phase 4.3 collection's payload/vector hash remains unchanged.
See [Phase 4.4 evidence](docs/PHASE_4_4_VERIFICATION.md).

Phase 4.5 verification: see [recorded evidence](docs/PHASE_4_5_VERIFICATION.md)
for test totals and five real questions against the existing collection. Three
policy questions receive cited answers, an unrelated question skips generation,
and a related question with missing policy details reports insufficient context.
Real prompt iterations and their rejected citation-only outputs are retained.
Existing collection payload/vector hashes remain unchanged.

Phase 4.6 verification: 21 Laravel tests (107 assertions), 260 Python tests with
all three live integrations enabled, Pint, Ruff and Composer validation pass.
A real PDF upload, MariaDB worker, four Qdrant chunks, cited Ollama answer,
two-user isolation, and deletion with preserved source history were verified.
Original Qdrant collection hashes remain unchanged. See
[Phase 4.6 evidence](docs/PHASE_4_6_VERIFICATION.md) and the
[Laravel API guide](docs/LARAVEL_API_GUIDE.md). Phase 4.10 remains planned.

Phase 4.6.1 adds the pnpm-managed React dashboard, validated per-request generation
controls, document selection, authenticated statistics and safe read-only service
configuration. A nullable additive document indexing-duration column preserves
historical records. All earlier Python and Laravel functionality remains available.
See [dashboard startup and verification](docs/PHASE_4_6_1_VERIFICATION.md).
That phase did not add advanced retrieval, streaming or conversational memory.

Phase 4.7.1 adds BM25 over cached authorized payloads, hybrid reciprocal rank
fusion, lazy optional CPU cross-encoder reranking, nullable actual timing metrics,
validated Laravel forwarding and source persistence, and Playground stage tables.
It preserves existing collections and uses an isolated verification collection.
Phase 4.7.2 subsequently adds rewriting, multi-query retrieval and compression.
Formal evaluation remains planned. See [real scores, tests and limitations](docs/PHASE_4_7_1_VERIFICATION.md).

Phase 4.7.2 adds independently disabled-by-default rewriting, multi-query retrieval
and extractive sentence compression, using only existing Ollama models and native
services. The original question and source snapshots are preserved; failures are
visible. The five-mode comparison is a manual experiment, not an evaluation engine.
See [tests, native measurements and limitations](docs/PHASE_4_7_2_VERIFICATION.md).

Phase 4.7.3 adds offline evaluation. A fixed 15-document fictional corpus (81 chunks,
dedicated `phase_4_7_3_evaluation` collection) and 30 labeled cases run through the
unchanged RAG pipeline in eight configurations. Deterministic metrics (precision/
recall@k, MRR, context recall, string-based answer correctness, abstention, citation
validity/support, latency, provider tokens) and a deterministic failure stage per
failed case are saved per run; a separate LLM judge adds labeled estimates. Runs are
CLI-only; FastAPI and Laravel expose them read-only to a dashboard Evaluation page.
The labels are not yet human-reviewed and 30 cases cannot establish small differences.
See [commands, results and limitations](docs/PHASE_4_7_3_VERIFICATION.md).
Phase 4.8 adds read-only function calling to AI Chat. `qwen2.5:3b` selects one of
`count_documents`, `list_documents` or `search_documents` through native Ollama tool calling.
Python validates the selection, then Laravel re-validates it against its own allowlist
and runs it for the Sanctum user only. Count and list answers must contain the exact
count or filenames, otherwise a template is used. Rejected selections fall back to
document search. On 24 unreviewed cases, exact tool accuracy was 54 % (87.5 % after
fallback), adding about 1.5 s per question on CPU.
See [commands, results and limitations](docs/PHASE_4_8_VERIFICATION.md).

Phase 4.9 adds a separate Agent page. Laravel runs a bounded loop in a one-attempt queued job:
at most 5 steps and 120 seconds, checked before every step, and one active run per user.
Each step asks the stateless Python `/agent/step` for one decision from `qwen2.5:3b`.
Laravel re-validates the call and runs one of four read-only tools for the run's owner. The model
sees run-scoped `D1`/`D2` references, never UUIDs. Invalid, unknown and repeated calls are never
executed. Final answers must be grounded in tool results; otherwise a deterministic summary is shown,
marked incomplete. On 15 unreviewed cases, task success was 47 % (5/10 one-step, 2/5 two-step).
See [traces, results and limitations](docs/PHASE_4_9_VERIFICATION.md).
Phase 4.10 has not been implemented.
