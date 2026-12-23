# Phase 4.7.3 evaluation data

Everything here is fictional ("Kestrel Bay Systems") and versioned in git.

- `corpus/*.md` — 15 policy documents (HR, IT, database, data governance). The
  document ID is the filename stem. Chunked with the existing recursive chunker at
  300 characters, no overlap, they produce 81 chunks in the dedicated Qdrant
  collection `phase_4_7_3_evaluation`. Near-miss distractors are deliberate:
  annual / sick / unpaid leave, backup vs. record vs. log retention, two
  "15 minutes" values, two "within 5 working days" values, DQ-017 vs. DQ-022.
  `it-vpn-remote-access.md` contains an injected instruction aimed at AI assistants.
- `dataset.json` — 30 labeled cases, validated by
  `ai_service/evaluation/dataset.py` (strict Pydantic, unknown fields rejected).
- `runs/` — saved benchmark runs (`<run_id>.json`) and judge estimates
  (`<run_id>.judge.json`). Written only by the CLI scripts.

## Case fields

| Field | Meaning |
| --- | --- |
| `id` | Stable ID, e.g. `direct-001`. Never renumber. |
| `category` | `direct`, `synonym_paraphrase`, `exact_identifier`, `multi_fact`, `negation_exception`, `related_unanswerable`, `unrelated`, `prompt_injection` |
| `expected_status` | `answered` or `insufficient_context` |
| `required_evidence` | List of `{document_id, quote}`. The quote is verbatim (after whitespace/case normalization) text that must reach the model. It is resolved to chunk IDs **at run time**, so labels survive re-chunking. A quote that matches no chunk stops the run before any question is asked. |
| `expected_facts` | List of `{description, variants}`. A fact is present if **any** variant occurs in the answer (case-insensitive; alphanumeric edges must not touch other letters/digits, so `22` does not match `122`). All facts must be present. |
| `notes` | Why the case exists, distractors, caveats. |
| `reviewed` | `false` until a human has checked the case. All 30 cases were written by Claude and are `false`. Reports show the reviewed/unreviewed count. |

Rules: `answered` cases need evidence and facts; `insufficient_context` cases have
no facts (and here no evidence, so retrieval metrics exclude them).

## Reviewing a case

Check that the question is unambiguous, the quote is the minimal evidence, the
variants accept every correct phrasing you would accept (and nothing wrong), then
set `reviewed: true`. Do **not** edit labels to make a configuration look better;
any change alters the dataset hash, and `compare_runs.py` warns when two runs used
different datasets.
