// Read-only benchmark run shapes (Python CLI output proxied by Laravel).
export type Coverage = { mean: number | null; n: number };
export type Latency = { median: number | null; p95: number | null; n: number };
export const STAGES = [
  "retrieval",
  "context",
  "generation",
  "abstention",
  "error",
] as const;
export type Stage = (typeof STAGES)[number];
export type Aggregate = {
  cases: number;
  errors: number;
  answer_correctness: Coverage;
  precision_at_k: Coverage;
  recall_at_k: Coverage;
  mrr: Coverage;
  context_recall: Coverage;
  correct_refusal_rate: Coverage;
  wrong_refusal_rate: Coverage;
  citation_validity: Coverage;
  citation_support: Coverage;
  latency_ms: Latency;
  stage_latency_ms: Record<string, Latency>;
  provider_tokens: Record<string, { total: number | null; n: number }>;
  estimated_prompt_tokens: Coverage;
  failures_by_stage: Record<Stage, number>;
  by_category: Record<string, { cases: number; correct: number }>;
};
export type RetrievedChunk = {
  rank: number;
  chunk_id: string;
  document_id: string;
  text: string;
  similarity: number | null;
  bm25_score: number | null;
  rrf_score: number | null;
  reranker_score: number | null;
  relevant: boolean;
};
export type CaseResult = {
  config: string;
  case_id: string;
  category: string;
  question: string;
  expected_status: string;
  expected_facts: { description: string; variants: string[] }[];
  required_evidence: { document_id: string; quote: string }[];
  status: string | null;
  answer: string | null;
  raw_answer?: string | null;
  error: string | null;
  failure_stage: Stage | null;
  wall_ms: number;
  retrieved?: RetrievedChunk[];
  context?: {
    source_id: number;
    chunk_id: string;
    document_id: string;
    context_text: string;
    compressed: boolean;
  }[];
  timings?: Record<string, number | null>;
  optimization?: { status: string | null; effective_queries: string[] | null };
  metrics: Record<string, unknown>;
};
export type JudgeAggregate = {
  judged: number;
  faithfulness: Coverage & { unknown: number };
  answer_relevance: Coverage & { unknown: number };
};
export type Run = {
  run_id: string;
  created_at: string;
  completed_at: string | null;
  status: string;
  git: { commit: string | null; dirty: boolean | null };
  dataset: {
    version: string;
    sha256: string;
    case_count: number;
    reviewed: number;
    unreviewed: number;
  };
  corpus: {
    sha256: string;
    documents: number;
    chunks: number;
    collection: string;
    chunking: Record<string, unknown>;
  };
  models: Record<
    string,
    {
      name: string;
      digest?: string | null;
      revision?: string;
      resolved_commit?: string | null;
    }
  >;
  prompt_versions: Record<string, string>;
  settings: Record<string, Record<string, unknown>>;
  configurations: { name: string; label: string }[];
  cold_start: Record<string, Record<string, unknown>> | null;
  results: CaseResult[];
  aggregates: Record<string, Aggregate>;
  judge: {
    rubric_version: string;
    disclaimer: string;
    status: string;
    aggregates: Record<string, JudgeAggregate>;
  } | null;
};
export type RunSummary = {
  run_id: string;
  created_at: string | null;
  status: string | null;
  reviewed: number | null;
  unreviewed: number | null;
  case_results: number;
  judge_available: boolean;
};

/** Null means "does not apply" and must never render as zero. */
export function percent(value: number | null | undefined) {
  return value == null ? "n/a" : `${(value * 100).toFixed(1)}%`;
}
export function ms(value: number | null | undefined) {
  return value == null
    ? "n/a"
    : value >= 1000
      ? `${(value / 1000).toFixed(2)} s`
      : `${value.toFixed(1)} ms`;
}
export function score(value: number | null | undefined) {
  return value == null ? "n/a" : value.toFixed(3);
}
export function failures(
  results: CaseResult[],
  stage: Stage | "all",
  config: string | "all",
) {
  return results.filter(
    (r) =>
      r.failure_stage !== null &&
      (stage === "all" || r.failure_stage === stage) &&
      (config === "all" || r.config === config),
  );
}
export function chartPoints(run: Run) {
  return run.configurations
    .filter((c) => run.aggregates[c.name])
    .map((c) => ({
      name: c.label,
      latency: run.aggregates[c.name].latency_ms.median,
      correctness: run.aggregates[c.name].answer_correctness.mean,
    }))
    .filter((p) => p.latency != null && p.correctness != null)
    .map((p) => ({
      name: p.name,
      latency: (p.latency as number) / 1000,
      correctness: (p.correctness as number) * 100,
    }));
}
