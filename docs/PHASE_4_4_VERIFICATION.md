# Phase 4.4 verification

Actual service run started at **2026-12-03T06:33:07.219178+00:00** (2026-12-03, Asia/Amman).

Native Qdrant **1.20.3**, Ollama **nomic-embed-text**, `OLLAMA_NUM_GPU=0`.
No Docker or OCR was used. Full responses, extracted text and chunks are in
[machine-readable evidence](phase-4.4-verification.json). Actual standalone
[example output](phase-4.4-examples.json) is saved separately.

## Real indexing

`recursive`, size **200 Unicode characters**, overlap **40 characters**.
Separate collection: `ai_knowledge_hub_chunks`, cosine distance.

| Source | Documents | Chunks / new embeddings | Dimensions | Operation ms | Embedding batch ms | Ollama input tokens |
| --- | --- | --- | --- | --- | --- | --- |
| PDF | 1 | 6 / 6 | 768 | 261.284 | 138.427 | 172 |
| DOCX | 1 | 6 / 6 | 768 | 178.767 | 154.867 | 199 |
| TXT | 1 | 6 / 6 | 768 | 169.747 | 143.279 | 195 |
| MD | 1 | 6 / 6 | 768 | 165.877 | 133.559 | 196 |

**Total: 4 documents, 24 chunks, 768 dimensions**, confirmed by exact Qdrant
count and payload grouping. Each source produced 6 chunks. The first operation
also performed a separate real compatibility probe (19.723 ms, 13 input tokens).
Batch usage is Ollama-reported, not estimated per chunk.

## Real retrieval

Qdrant performed exact cosine ranking for these searches. Each search embedded
one query; all document vectors were reused.

| Query | Rank 1 source / PDF page | Actual similarity | Query embedding ms | Qdrant SDK ms | Operation ms |
| --- | --- | --- | --- | --- | --- |
| How many paid vacation days do employees receive? | phase44-pdf / 2 | 0.86179700 | 19.013 | 21.030 | 40.179 |
| How can I reset a forgotten password? | phase44-pdf / 3 | 0.78754700 | 16.256 | 6.643 | 23.031 |
| How should I back up MariaDB and verify recovery? | phase44-pdf / 4 | 0.81006587 | 15.971 | 6.858 | 22.935 |

These are measured example results, not a relevance benchmark or probabilities.
The four files intentionally repeat similar policies, so top results can be
near-duplicates across formats. Metadata filtering for Training/policy also
succeeded: password-reset rank 1 score **0.7550458**.

## Actual extraction and chunks

PDF page 2 extracted text:

```text
HR leave policy: Employees receive twenty paid vacation days per year.
Request leave through the HR portal at least five working days in advance.
Managers approve requests before travel bookings.
```

PDF page 3 chunks (zero-based global indexes 2 and 3):

Index 2, page 3, offsets [0, 188):

```text
IT account support: Reset a forgotten password using the self-service
password portal. If multi-factor authentication is unavailable, contact the
IT support desk and verify your identity. 
```

Index 3, page 3, offsets [148, 227):

```text
 support desk and verify your identity. Never share passwords with
colleagues.

```

The offsets show the actual 40-character overlap. The full JSON retains exact
whitespace; this Markdown display is only a readable excerpt.

## Reuse, update, deletion and isolation

- Reindexing each file reused all 6 embeddings: **zero new chunk embeddings**,
  empty `embedding_batches`, and no invented token usage.
- A fresh service/client listed all 4 documents / 24 chunks, performed its own
  measured compatibility probe, then reused all 6 TXT vectors with zero chunk
  inference. The reuse operation took **3.608 ms**.
- Updating a temporary 3-chunk document to 1 new chunk removed all 3 obsolete
  points. The update embedded 1 text and took **38.062 ms**.
- A real 29,998-character token-dense chunk was rejected by Ollama with
  `truncate: false`, surfaced as 502 with a context-length explanation.
  The existing text remained `Updated IT password policy.`; it was not replaced
  by truncated content.
- Deleting that temporary document removed its remaining point in **19.903 ms**.
- The existing Phase 4.3 collection retained **6 points**. Its full payload/vector
  SHA-256 before and after matched: `7976d210f30172b0b38eaf70a7f45c576c72cf20c73b5284c4aa277628745b89`.
- API preview and search ran through FastAPI TestClient with real upstream
  Qdrant/Ollama clients, without mock transports. The API search returned score
  **0.7962581** for password recovery.

## Automated checks (separate from the above real run)

- Default suite: **182 passed, 2 skipped**. Embedding responses are mocked and
  indexing uses the official local in-memory Qdrant engine; extraction uses real
  PDF/DOCX parsers and real fixture files.
- Full suite with `RUN_QDRANT_INTEGRATION=1`: **184 passed**. The two opt-in tests
  use real native Qdrant and real Ollama; they create and clean up uniquely named
  test collections. Existing Phase 4.1–4.3 tests remain preserved.
- Ruff lint and formatting checks pass.
- All five requested standalone scripts executed successfully, including PDF
  and DOCX extraction, all three chunkers, persistent indexing with reuse, and
  real query retrieval. Exact stdout is in the separate examples JSON.

## Reproduce

Start native Qdrant and Ollama as documented in the README. From
`python-ai-service/`:

```bash
uv sync --locked
uv run pytest
RUN_QDRANT_INTEGRATION=1 uv run pytest -q
uv run ruff check .
uv run ruff format --check .
uv run python examples/verify_document_processing.py
```

The verification script upserts IDs `phase44-pdf`, `phase44-docx`, `phase44-txt`,
and `phase44-md` into the configured chunk collection, leaving them available
for exploration. Use those IDs only for these demo fixtures. A subsequent run
will reuse their vectors, so its new-embedding counts/timings will differ from
this first run. Temporary update/delete fixtures are removed. Original Phase 4.3
data is checked before/after and not written.

Measurements reflect this host and actual run; they are not guaranteed timings.
Index timers exclude extraction/chunk preparation; SDK timings include client
and network work. No RAG answer generation, OCR or later phase was implemented.
