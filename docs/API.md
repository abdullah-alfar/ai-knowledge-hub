# Python REST contract — Phases 4.1–4.7.1

## Phase 4.1 embedding routes

- `GET /health`: `200`, service liveness only; no provider connection.
- `POST /api/v1/embeddings`: JSON `{"text":"Your sentence"}`.
- `POST /api/v1/embeddings/batch`: JSON `{"texts":["First sentence","Second sentence"]}`.

Successful embedding calls return HTTP 200 with:

| Field | Meaning |
| --- | --- |
| `model` | Model identifier returned by Ollama |
| `dimensions` | Number of coordinates in an actual returned vector |
| `vector` | Single route: complete numerical embedding |
| `vectors` | Batch route: complete embeddings in input order |
| `metrics.execution_ms` | Locally measured HTTP call plus response validation, in milliseconds |
| `metrics.ollama_total_duration_ns` | Ollama total duration, in nanoseconds, or null |
| `metrics.ollama_load_duration_ns` | Ollama load duration, in nanoseconds, or null |
| `metrics.ollama_prompt_eval_count` | Ollama input token count, or null |

No synthetic successful response is included here. Use Swagger `/docs`, curl or
the examples to see actual vectors from your installed model.

Invalid bodies return FastAPI's standard HTTP 422 validation response.
Provider errors return `{"detail":"Safe explanation"}` with HTTP 502 (upstream
HTTP/response failure), 503 (network failure), or 504 (timeout).
An upstream 400 may indicate a model context limit or unsupported model; 404 may
indicate a missing model or wrong base URL. These upstream errors map to 502 and
never contain arbitrary upstream response bodies.

The Python learning API binds to localhost in the documented commands. Laravel
provides the authenticated user-facing API and forwards verified document scopes;
these standalone Python endpoints must not be exposed as a public API.

## Phase 4.2 additions

All routes below return HTTP 200 on success and use the same safe provider error
mapping as Phase 4.1. Request fields not defined by the schema are rejected (422).

| Method and path | Request | Response |
| --- | --- | --- |
| POST `/api/v1/similarity` | `{"text_a":"Reset password","text_b":"Recover account"}` | `model`, `dimensions`, `similarity`, `metrics` |
| POST `/api/v1/documents` | `{"documents":[{"id":"it-1","text":"Reset passwords in the identity portal."}]}` | `model`, `dimensions`, `count`, `documents`, `reused_documents`, `metrics` |
| GET `/api/v1/documents` | No body | `model`, `dimensions`, `count`, `documents` |
| POST `/api/v1/search` | `{"query":"Forgot password","top_k":3,"min_similarity":0.6}` | `query`, `model`, `dimensions`, `indexed_documents`, effective `top_k` and `min_similarity`, `results`, `metrics` |
| DELETE `/api/v1/documents` | No body | `cleared_documents` |

Each search result contains `id`, original `text`, `similarity` in [-1, 1], and
one-based `rank`. Results are descending by score; ties preserve index order.
Minimum similarity is inclusive. `top_k` (integer 1–64) and `min_similarity`
(finite number -1 to 1) are optional/null to use configured defaults.

Index requests replace the whole collection, with 1–64 documents. IDs are unique,
nonblank strings of 1–128 characters. Text/query/comparison fields are nonblank
strings, max 32,000 characters; the model task prefix must also fit that limit.
Identical ID/text pairs reuse embeddings. Removed IDs disappear; new/changed
entries are embedded together before atomically replacing the index. Failed
embedding leaves the previous index intact. GET does not expose stored vectors.
DELETE clears vectors and metadata. Empty listings/searches have null model and
dimensions; empty searches return no hits and make no provider request.

Search and compare call the existing Ollama provider. Search uses Nomic query and
document task prefixes; comparison uses the document prefix on both texts.
The original Phase 4.1 routes do not add prefixes. Returned model or dimension
changes that would mix incompatible vectors return 502 with a clear/rebuild
message. Rebuild after any model or prefix change.

Phase 4.2 `metrics` fields:

| Field | Meaning |
| --- | --- |
| `execution_ms` | Measured operation time, including lock waiting where applicable, excluding initial validation and final serialization |
| `similarity_ms` | Measured comparison or search scoring/filtering/ranking time; null when no scoring occurred |
| `embedded_texts` | Actual number of input texts sent for embedding in this operation |
| `embedding` | Phase 4.1 provider metrics object; null if no inference occurred |

No API key or authentication is provided. This is a localhost learning API with
one shared in-memory index per process. Use a single worker. Restart/reload loses
the Phase 4.2 collection. Its routes use no persistent storage or RAG.
See [captured real API responses](phase-4.2-api.json) for actual successful output.

## Phase 4.3 additions

These routes use persistent Qdrant storage independently of the Phase 4.2 index.
All return HTTP 200 on success. The original routes and their contracts are unchanged.

| Method and path | Request | Response |
| --- | --- | --- |
| GET or POST `/api/v1/qdrant/collection` | No body | Collection name, status, exact `count`, distance, model/dimension/prefix manifest, `metrics` |
| POST `/api/v1/qdrant/documents` | `{"documents":[{"id":"it-1","text":"Reset passwords in the identity portal.","metadata":{"department":"IT","category":"support"}}]}` | `collection`, `indexed_documents`, `reused_embeddings`, `metadata_updates`, `documents`, `metrics` |
| GET `/api/v1/qdrant/documents` | Query `limit` (1–64, default 20), optional `offset` UUID | `documents`, `next_offset` UUID or null, `metrics` |
| GET `/api/v1/qdrant/documents/{id}` | No body | `document`, `metrics` |
| PUT `/api/v1/qdrant/documents/{id}` | One document object including matching `id`, `text`, `metadata` | Same response as indexing; requires an existing document |
| DELETE `/api/v1/qdrant/documents/{id}` | No body | `deleted_document`, `metrics` |
| POST `/api/v1/qdrant/search` | `{"query":"Forgot password","top_k":3,"min_similarity":0.6,"filters":{"department":"IT","category":"support"},"exact":true}` | `query`, `model`, `dimensions`, `indexed_documents`, effective `top_k`, `min_similarity`, `exact`, `results`, `metrics` |

Indexing accepts 1–64 documents with unique IDs and the Phase 4.2 ID/text limits.
Omitted IDs remain stored. Unchanged ID/text pairs reuse their persisted embedding;
metadata-only updates overwrite payload without inference. Changed text receives a
new vector. `metadata` defaults to `{}` and accepts JSON values; `department` and
`category`, when present, must be nonblank strings. Unknown top-level fields are
rejected. PUT replaces text and metadata, rather than merging metadata fields.

Payload contains `id`, original `text`, `metadata`, SHA-256 `content_hash`, returned
`embedding_model` and `dimensions`. Business IDs map deterministically to Qdrant
UUID point IDs. Retrieval and scrolling never return vectors. Scroll in point-ID
order using `next_offset` from the previous response; it is not a numeric page.

Search filters accept only `department` and `category`: exact, case-sensitive
matches, combined with AND inside Qdrant. `top_k` and `min_similarity` retain
Phase 4.2 validation/defaults, but scoring, threshold application and ranking are
performed by Qdrant. Floating-point boundary behavior belongs to Qdrant. Each hit
contains `id`, `text`, full `payload`, `similarity` and one-based `rank`.
`exact` defaults to false; true requests exhaustive Qdrant search. Python does
not fetch all vectors, score, filter or sort Qdrant results. `indexed_documents`
is the total collection count before filtering. Empty collections skip query
embedding but can still require the first compatibility probe.

Missing collections are created lazily, including by information/read operations.
Each service instance embeds one compatibility-probe text and caches its model
and dimensions. Collection metadata must match configured/returned models,
dimensions and task prefixes; vector configuration must use one unnamed vector
with cosine distance. Incompatibility or malformed stored payloads return **409**;
existing collections are never automatically recreated or deleted.

Phase 4.3 metrics:

| Field | Meaning |
| --- | --- |
| `execution_ms` | Measured operation after validation and lock acquisition; excludes serialization |
| `qdrant_ms` | Sum of actual SDK call times, including network/client processing |
| `embedded_texts` | Actual document/query inputs embedded, excluding the compatibility probe |
| `embedding` | Actual provider metrics for document/query inference, otherwise null |
| `probe_embedded_texts` | 1 if this operation performed the initial real probe, otherwise 0 |
| `probe_embedding` | Actual provider metrics for that probe, otherwise null |

Missing documents return **404**; invalid requests **422**. Qdrant/embedding HTTP
failures return **502**, connection failures **503**, timeouts **504**, with safe
`{"detail":"Explanation"}` responses. A multi-document request is not a
transaction across writers; operations within one service instance are serialized.
There is no collection deletion endpoint, authentication, or tenant isolation.
These Phase 4.3 routes handle complete text documents; file extraction and chunking
use the Phase 4.4 routes below. There is no generated RAG answer.
See [real API responses](phase-4.3-api.json)
and [native restart verification](PHASE_4_3_VERIFICATION.md).

## Phase 4.4 additions

Independent chunk collection; all earlier routes remain unchanged. Successful
responses return 200. File routes accept `multipart/form-data` with `file` and
`document_id` (nonblank, max 128 characters). Filenames are sanitized basenames.
Supported extensions: `.pdf`, `.docx`, `.txt`, `.md`, `.markdown`.

| Method and path | Additional inputs | Response |
| --- | --- | --- |
| POST `/api/v1/chunks/preview/text` | None | `document_id`, `filename`, `file_type`, `pages` containing text and optional one-based `page_number`, `warnings` |
| POST `/api/v1/chunks/preview/chunks` | Optional form `chunk_size`, `chunk_overlap`, `chunking_strategy` | `document`, effective `options`, `chunks` with index, text, source page and offsets; no embedding or Qdrant calls |
| POST `/api/v1/chunks/documents` | Same options; optional `metadata` JSON object encoded as a form string | `document_id`, `total_chunks`, `reused_embeddings`, `removed_chunks`, `dimensions`, `embedding_model`, `warnings`, `metrics` |
| GET `/api/v1/chunks/documents` | Query `limit` 1–64 (default 20), integer `offset` ≥ 0 (default 0) | `document_count`, `chunk_count`, `documents`, integer/null `next_offset`, `metrics` |
| GET `/api/v1/chunks/documents/{document_id}` | None | `document_id`, `total_chunks`, `chunks` in zero-based index order, `metrics` |
| DELETE `/api/v1/chunks/documents/{document_id}` | None | `deleted_document`, `deleted_chunks`, `metrics` |
| GET `/api/v1/chunks/collection` | None | Collection status/count, cosine distance, model/dimension/prefix manifest and `kind: document_chunks`, `metrics` |
| POST `/api/v1/chunks/search` | Same JSON schema as Phase 4.3 search | `query`, `model`, `dimensions`, `indexed_chunks`, `top_k`, `min_similarity`, `exact`, ranked `results`, `metrics` |

Options use configured defaults when omitted. Size is 1–30,000 **Unicode
characters including whitespace**; overlap is ≥ 0 and less than size. Strategies:
`fixed`, `recursive`, `paragraph`. Invalid options return 422. Offsets are
page-relative character indexes `[start_char, end_char)`; chunks never cross PDF
pages. Non-PDF files have no inferred page numbers. Whitespace-only chunks are
omitted. Metadata follows Phase 4.3 JSON validation, including department/category.

POST with an existing document ID reindexes that document. Deterministic UUIDs
encode document ID, text hash and duplicate occurrence. Unchanged chunk text
reuses its vector; updated payloads replace metadata. All new embeddings validate
before writing. After successful upserts/payload updates, obsolete chunks are
removed. Qdrant multi-call writes are not transactional; retry the same document
ID after a write failure. DELETE removes every matching document-ID point.
There is no endpoint to drop the collection.

Stored payload fields: `document_id`, `chunk_id`, `chunk_index`, `total_chunks`,
`filename`, `file_type`, optional `page_number`, `text`, `content_hash`,
`chunking_strategy`, `chunk_size`, `chunk_overlap`, `embedding_model`, `dimensions`,
`metadata`, `start_char`, `end_char`. Retrieval does not return stored vectors.
Search hits include `document_id`, `chunk_id`, alias `id` (chunk ID), `text`,
full `payload`, `similarity`, and one-based `rank`. Qdrant performs ranking.

Index `metrics.embedding_batches` holds each actual Ollama batch's measured
`execution_ms` and provider-reported durations/token counts. `embedded_texts`
counts new chunk embeddings; reused chunks add no usage. The inherited
`embedding` field is null for indexing; it holds query inference metrics for
search. `probe_embedded_texts`/`probe_embedding` expose separate compatibility
work. `qdrant_ms` measures SDK calls. Operation timing excludes extraction,
chunk preparation and serialization for indexing. Previews report no model metrics.

Errors: 413 (source/extracted size or chunk count), 415 (unsupported extension),
422 (invalid options/metadata, corrupt or empty content, encrypted PDF, scanned/
blank PDF with no extractable text). Mixed PDFs retain readable pages with
warnings for unreadable pages; OCR is never performed. Missing documents return
404. Collection/model incompatibility and upstream errors use Phase 4.3 mappings.
All source reads are bounded; multipart spool files are closed even on failure.
Multipart parsing can precede this application limit. Original files are not saved.

## Phase 4.5 — grounded RAG

Both routes accept this JSON contract (only `question` is required):

```json
{
  "question": "How do I reset my password?",
  "top_k": 5,
  "min_similarity": 0.7,
  "max_context_tokens": 2000,
  "document_id": "my-policies",
  "filters": {"department": "Training", "category": "policy"}
}
```

Unknown fields are rejected. Question is nonblank, at most 4000 characters;
top-k is integer 1–64; threshold finite -1..1; estimated context budget integer
1–32768; document ID is nonblank and at most 128 characters. Omitted settings use
RAG configuration defaults, independent of earlier search defaults. Metadata
filters and the optional document ID apply together in Qdrant.

### POST /rag/preview

Runs query embedding, Qdrant retrieval and context selection, never generation.
Returns `question`, `prompt_version`, `generation_model`, `retrieved_chunks`
(original ranked hits), `sources` (selected chunks), `excluded` (chunk IDs and
reasons), `context` (serialized source array), exact system/user `messages`,
`token_budget` and measured retrieval `metrics`. Original source `text` and
`context_text` after overlap removal are both visible. Source IDs start at 1 and
refer only to selected context. Empty selection is valid.

### POST /rag/ask

Runs one retrieval and optionally one generation; preview is not a second search.
Returns `question`, `answer`, `status`, `sources`, `cited_source_ids`,
`prompt_version`, `token_budget`, `metrics`, `error`, `generated_output`.
Statuses: `answered`, `insufficient_context`, `invalid_generated_output`,
`generation_failed`. All four pipeline outcomes return 200. No selected sources
means insufficient context with no LLM call and null actual token counts.
Generation failure or invalid output means null answer; raw generated content is
exposed only when generation returned it. Do not display rejected output as an answer.

Each source includes `source_id`, `document_id`, `chunk_id`, `filename`,
`page_number`, `similarity`, original `text`, selected `context_text`, `metadata`.
Citation validation checks `[1]` syntax and membership, not factual entailment.

Metrics include retrieved/selected/excluded counts, `embedding_ms`, `retrieval_ms`
(Qdrant), `generation_ms`, full `execution_ms`, and actual `input_tokens`/
`output_tokens` from Ollama or null when unavailable. Nested `retrieval` exposes
first-use compatibility probe metrics separately; nested `generation` preserves
provider timings. `token_budget.estimated_*` values are conservative UTF-8-byte
estimates with formatting allowance, not actual tokenizer counts. Output tokens
are reserved before selection. See README for estimator limitations.

Request/configuration budget violations return 422. Embedding and Qdrant failures
use existing safe error handlers. Generation errors stay in `generation_failed`
with a safe message and elapsed time, without fabricated usage or fallback text.
These routes do not update or delete indexed chunks. Existing endpoints and
Phase 4.3 collections are preserved. The existing chunk search additionally
accepts optional `document_id`; omitting it preserves earlier behavior.

## Phase 4.7.1 — advanced retrieval

The same `/rag/preview` and `/rag/ask` routes accept these optional fields:

| Field | Default / validation |
| --- | --- |
| `retrieval_strategy` | `semantic`; one of `semantic`, `bm25`, `hybrid` |
| `candidate_top_k` | Configured 20; integer 1–64, at least effective final limit |
| `final_top_k` | Existing `top_k`, then configured 5; integer 1–64 |
| `bm25_k1` | Configured 1.5; greater than 0 through 10 |
| `bm25_b` | Configured 0.75; 0–1 |
| `rrf_k` | Configured 60; integer 1–10000 |
| `reranking_enabled` | Configured false; boolean |

If candidate count is omitted, it expands to accommodate the effective final
limit. `final_top_k` takes precedence over legacy `top_k`. Existing
`min_similarity` only filters semantic candidates by cosine similarity; it never
filters BM25, RRF or cross-encoder scores. All strategies enforce `document_ids`,
`document_id` and metadata filters before ranking. `document_ids: []` allows none;
omitting the scope is intended only for trusted standalone use.

Preview adds `retrieval_stages` with `semantic`, `bm25`, `rrf`, `candidates`,
`reranked` and `final` lists. Each hit carries its original payload/text and
available scores/ranks: `similarity`, `semantic_rank`, `bm25_score`, `bm25_rank`,
`rrf_score`, `original_rank`, `reranker_score`, `reranker_rank`, and current `rank`.
Unused stages are empty. These scores have different scales; raw reranker logits
are not probabilities. BM25-only sources have null cosine similarity.

Metrics add `semantic_retrieval_ms`, `bm25_ms`, `rrf_ms`, `rerank_ms`,
`reranker_load_ms`, `total_retrieval_ms`, `candidate_count`,
`final_selected_count`, and `retrieval_strategy`. Unperformed operations are null;
preview's `generation_ms` is null. Load time is measured only on a cold model load
and included in total retrieval time. Candidate/final counts describe retrieval;
`selected_chunks` describes the subsequent context budget selection.

Preview may call the embedding model and optional cross-encoder, but never the
answer generation model. A requested unavailable reranker returns 503; failed or
invalid inference returns 502 without silent fallback. See
[verification](PHASE_4_7_1_VERIFICATION.md) for actual model measurements and
[README](../README.md) for examples, CPU model installation and cache limitations.
