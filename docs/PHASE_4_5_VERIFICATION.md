# Phase 4.5 — native RAG verification

Executed at **2026-12-03T09:20:05.864621+00:00** (UTC). This is a real local CPU run, not mocked inference.

## Environment and preserved data

- Native Qdrant, Ollama 0.40.19, `nomic-embed-text` and `qwen2.5:3b`; `num_gpu=0`.
- Existing `ai_knowledge_hub_chunks`: **1 document, 4 chunks, 768 dimensions**, cosine distance.
- Document `my-policies`, `policies.pdf`; metadata `department=Training`, `category=policy`.
- Page 1 is a title, page 2 HR leave, page 3 IT account support, page 4 MariaDB administration.
- This is the current user index, not the older Phase 4.4 sample-run snapshot of 4 documents / 24 chunks.
- Defaults: top-k 5, minimum similarity 0.7, estimated source budget 2000, context window 8192, output reserve 500, temperature 0.1, top-p 0.9.
- Prompt version: `grounded-policy-qa@1.0.2`. No documents were indexed, updated or deleted by the five-question verification script.

## Actual questions, answers and manual source assessment

This is a manual inspection against the returned policy text, not an automated factuality score or a general quality benchmark. Source `[1]` is local to each answer.

| Question | Selected score / page | Status | Actual input/output tokens | Embedding / Qdrant / generation / total ms |
| --- | --- | --- | --- | --- |
| How many vacation days do employees receive? | 0.86057130 / p2 | `answered` | 433/24 | 23.16 / 7.39 / 2500.99 / 2533.01 |
| How do I reset my password? | 0.79149170 / p3 | `answered` | 438/45 | 17.82 / 6.85 / 5290.15 / 5315.84 |
| How often should MariaDB be backed up? | 0.85768616 / p4 | `answered` | 434/24 | 21.12 / 6.54 / 3447.61 / 3476.25 |
| What is the name of the actor who died today? | No hit ≥ 0.7 | `insufficient_context` | null/null (no generation) | 25.85 / 6.49 / 0.00 / 33.11 |
| How many sick leave days do employees receive? | 0.80646664 / p2 | `insufficient_context` | 435/29 | 27.62 / 7.04 / 3726.70 / 3762.40 |

### How many vacation days do employees receive?

> Employees receive twenty paid vacation days per year. [1]

Supported: page 2 explicitly says employees receive twenty paid vacation days per year.

Selected source `[1]`: `my-policies` / `0939d735-4cca-5c18-8437-146d65482674`, `policies.pdf`, page 2.

Actual original chunk:

```text
HR leave policy: Employees receive twenty paid vacation days per year.
Request leave through the HR portal at least five working days in advance.
Managers approve requests before travel bookings.
```

Retrieved/selected/excluded: 1/1/0; validated citation IDs: `[1]`.

### How do I reset my password?

> To reset a forgotten password, use the self-service password portal. If multi-factor authentication is unavailable, contact the IT support desk and verify your identity. [1]

Supported: page 3 explicitly prescribes the self-service portal, or IT identity verification when MFA is unavailable.

Selected source `[1]`: `my-policies` / `8ba055e1-1e5a-5989-9282-f63833508755`, `policies.pdf`, page 3.

Actual original chunk:

```text
IT account support: Reset a forgotten password using the self-service
password portal. If multi-factor authentication is unavailable, contact the
IT support desk and verify your identity. Never share passwords with
colleagues.
```

Retrieved/selected/excluded: 1/1/0; validated citation IDs: `[1]`.

### How often should MariaDB be backed up?

> MariaDB should be backed up every night. [1]

Supported: page 4 explicitly requires nightly MariaDB backups. The answer does not claim unsupported schedules.

Selected source `[1]`: `my-policies` / `ab3f62ed-c6ea-5e24-9fb2-e0d232906f28`, `policies.pdf`, page 4.

Actual original chunk:

```text
Database administration: Back up MariaDB every night using mariadb-backup.
Encrypt backup archives and keep them for thirty days. Test restoration
monthly on an isolated server before relying on a backup.
```

Retrieved/selected/excluded: 1/1/0; validated citation IDs: `[1]`.

### What is the name of the actor who died today?

> The retrieved documents do not provide enough information to answer.

Appropriate abstention: no policy chunk met the threshold. The generation model was never called; no actor name was invented.

Retrieved/selected/excluded: 0/0/0; citation IDs: `[]`; actual generation usage is unknown/not applicable (`null`).

### How many sick leave days do employees receive?

> The provided context does not contain information about sick leave days. [1]

Appropriate abstention: the retrieved HR chunk is strongly related (0.80646664), but describes vacation rather than sick leave. It supplies no sick-leave entitlement. The model correctly does not reuse the twenty vacation days as sick leave. Its [1] points to the inspected HR context; a citation alone cannot prove absence in a broader corpus.

Selected source `[1]`: `my-policies` / `0939d735-4cca-5c18-8437-146d65482674`, `policies.pdf`, page 2.

Actual original chunk:

```text
HR leave policy: Employees receive twenty paid vacation days per year.
Request leave through the HR portal at least five working days in advance.
Managers approve requests before travel bookings.
```

Retrieved/selected/excluded: 1/1/0; validated citation IDs: `[1]`.

## Exact prompts, token accounting and timing

The [full machine-readable run](phase-4.5-verification.json) records all original hits, selected sources, exact system/user message strings, context, exclusions, model output JSON, validated citations, budget estimates, actual Ollama counts/durations, and application timers. Preview and ask are separate measured operations, each embedding its question once. Only ask invokes generation. The ask timing in the table includes its own retrieval; it does not include the separate preview.

UTF-8 byte-based context estimates include source formatting and metadata. They are not actual tokenizer counts. The 500-token output allowance is a reservation, not generated usage. Actual input counts in this run were 433–438 for generation; the conservative prompt estimates were over 2400. First-use dimension/model probe metrics are separately recorded in the index listing. Repeated queries reuse stored document vectors.

Timings are observations on this machine with model caches and other local work; they are not a controlled performance benchmark. Null usage is never replaced with estimated or invented token counts.

## Real prompt development, including failures

- [Initial run](phase-4.5-initial-verification.json), `grounded-policy-qa@1.0.0`: three supported questions yielded only `[1]`. The original membership validator accepted these, demonstrating that syntactically valid citations do not make a useful answer.
- Added a citation-only rejection and complete-sentence instructions. [Intermediate run](phase-4.5-intermediate-verification.json), version 1.0.1: vacation succeeded; password and backup still returned `[1]` and were correctly rejected as `invalid_generated_output`.
- Version 1.0.2 includes an explicit JSON response example, nested context data and the question after context. The final five-question run above produced three supported answers and two correct abstentions. This is evidence for these examples only; future model output can still be invalid or unsupported.
- A [concurrent run](phase-4.5-concurrent-verification.json) overlapped an opt-in integration test: original collection hashes stayed identical, but its all-collections equality flag is false because the test temporarily created its uniquely named collection. The final run was repeated after that test finished; all-collection hashes match.

## Automated checks and real integration checks

Default test command (mocked model responses, plus official in-memory Qdrant tests):

```bash
uv run --project python-ai-service pytest -q
```

**229 passed, 3 skipped**. These tests include all earlier phase tests. Mock execution timings and synthetic vectors are not real model measurements.

Real native integrations enabled:

```bash
RUN_QDRANT_INTEGRATION=1 RUN_RAG_INTEGRATION=1 uv run --project python-ai-service pytest -q
```

**232 passed** (17.09 seconds in the recorded invocation). Three opt-in real tests exercised Qdrant/Ollama including real RAG generation, no-context abstention, chunk indexing and embedding reuse. Each writes only its unique temporary test collection and cleans that collection up. Existing policy collections are preserved. Two warnings concern Starlette HTTPX deprecation and local Qdrant exact-search parameters; no failures.

```bash
uv run --project python-ai-service ruff check python-ai-service
uv run --project python-ai-service ruff format --check python-ai-service
```

Lint passed; all 57 Python files passed formatting checks.

## Standalone and REST checks

- All five requested standalone examples executed against native services without starting FastAPI. [Smoke evidence](phase-4.5-smoke.json) contains preview, context inspection, ask and a custom interactive query followed by blank-line exit.
- [Comparison output](phase-4.5-comparison.txt): without RAG, the model explains that vacation depends on company/location; with RAG, it answers twenty paid vacation days with `[1]`. Both calls include actual usage and latency. This single comparison is not a measured improvement score.
- FastAPI TestClient exercised the real app lifecycle, real HTTPX Ollama provider and native Qdrant (no mocked services). `/rag/preview` and `/rag/ask` both returned 200 with document/department filters. Preview had no generation metrics; ask returned a cited policy answer. This is an in-process HTTP contract check, not a deployed-network load test.

## Data preservation

The final read-only run compared sorted point IDs, payloads and stored vectors in every existing collection before and after. Qdrant computes search ranking; vectors were read here only to hash preservation evidence.

| Collection | Points | Payload/vector SHA-256 before = after |
| --- | --- | --- |
| `ai_knowledge_hub` | 6 | `7976d210f30172b0b38eaf70a7f45c576c72cf20c73b5284c4aa277628745b89` |
| `ai_knowledge_hub_chunks` | 4 | `dc97015c4595abd665d3b853cc45ca0ab7ea6b4d7daeef21d0785d4b968ac847` |
| `star_charts` | 5 | `561240f81f7960611535c226bdb1e8c83cf036f06da4446eca8f77a195310cc5` |

**`collections_unchanged: true`**. No collection recreation, migration or deletion was needed. No Docker, Laravel/MariaDB integration, memory, tools, agents, reranking or hybrid search was added. MariaDB remains the planned relational application database for Laravel.

## Reproduce

From the repository root, with native Qdrant and Ollama already running:

```bash
ollama pull nomic-embed-text
ollama pull qwen2.5:3b
uv sync --project python-ai-service --locked
uv run --project python-ai-service python python-ai-service/scripts/verify_rag.py
```

This overwrites the final evidence JSON with a fresh real run against your current index. Scores, status, answers and timings may differ if documents, models, configuration or runtime conditions change. Run previews first when adjusting thresholds/context limits. The script performs no document writes.

## Limits

Citation validation proves only allowed reference syntax/membership and a nonempty textual answer. It does not prove entailment, completeness, or resistance to prompt injection. Injection tests check prompt-role separation and rejection of invented citation IDs, not universal model obedience. Token budgeting uses a conservative estimator, not the model tokenizer; it rejects reported context overrun/output exhaustion but cannot prove a configurable provider never truncated internally. The document examples are fictional policies, not general employment or database advice.
