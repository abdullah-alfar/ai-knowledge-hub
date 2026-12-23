export type User = { id: number; name: string; email: string };
export type Document = {
  id: string;
  original_filename: string;
  mime_type: string;
  file_size: number;
  status: string;
  total_chunks: number;
  indexing_error: string | null;
  indexing_ms: number | null;
  indexed_at: string | null;
  created_at: string;
  updated_at: string;
};
export type Page<T> = {
  data: T[];
  meta?: { current_page: number; last_page: number; total: number };
  current_page?: number;
  last_page?: number;
  total?: number;
  links?: unknown;
};
export type Conversation = { id: number; title: string; updated_at: string };
export type Metrics = {
  optimization?: OptimizationSnapshot["query_optimization"];
  compression?: OptimizationSnapshot["compression"];
  inspection?: OptimizationSnapshot;
  embedding_ms?: number | null;
  retrieval_ms?: number;
  generation_ms?: number | null;
  execution_ms?: number;
  input_tokens?: number | null;
  output_tokens?: number | null;
  [key: string]: unknown;
};
export type Source = {
  source_id: number;
  document_id: string;
  chunk_id: string;
  filename: string;
  page_number: number | null;
  similarity: number | null;
  source_text?: string;
  text?: string;
  metadata?: Record<string, unknown>;
};
export type Message = {
  id: number;
  role: string;
  content: string;
  status: string;
  model: string | null;
  metrics: Metrics | null;
  sources: Source[];
  tool?: ToolCall | null;
  created_at: string;
};
export type ToolDocument = {
  filename: string;
  status: string;
  created_at: string;
};
export type ToolCall = {
  version: string;
  status: "executed" | "rejected";
  tool: "count_documents" | "list_documents" | "search_documents" | null;
  arguments: Record<string, string | number | null> | null;
  proposed_tool: string | null;
  rejection_reason: string | null;
  result:
    | { count: number; status: string | null }
    | { documents: ToolDocument[]; status: string | null; limit: number }
    | null;
  answer_source: "llm" | "template" | "rag" | null;
  fallback_reason: string | null;
  fallback_tool: string | null;
  latency_ms: {
    selection: number | null;
    execution: number | null;
    answering: number | null;
  } | null;
};
export type Dashboard = {
  documents: {
    total: number;
    chunks: number;
    statuses: Record<string, number>;
  };
  conversations: number;
  questions: number;
  outcomes: Record<string, number>;
  averages: Record<string, number | null>;
  tokens: Record<string, number | null>;
  similarity: {
    average: number | null;
    minimum: number | null;
    maximum: number | null;
    count: number;
  };
  activity: {
    date: string;
    questions: number;
    input_tokens: number | null;
    output_tokens: number | null;
    execution_ms: number | null;
  }[];
};
export type Settings = {
  embedding_model?: string;
  generation_model?: string;
  dimensions?: number | null;
  min_similarity?: number;
  top_k?: number;
  max_context_tokens?: number;
  context_window?: number;
  temperature?: number;
  top_p?: number;
  max_output_tokens?: number;
  services: Record<string, boolean>;
  message?: string;
};
export type Preview = OptimizationSnapshot & {
  status?: string;
  retrieved_chunks?: unknown[];
  retrieval_stages?: Record<string, RetrievalHit[]>;
  sources: Source[];
  excluded?: unknown[];
  context?: string;
  messages: { role: string; content: string }[];
  token_budget?: Record<string, unknown>;
  metrics?: Metrics;
  [key: string]: unknown;
};

export type RetrievalHit = {
  chunk_id: string;
  rank: number;
  original_rank?: number;
  final_rank?: number;
  semantic_rank?: number;
  bm25_rank?: number;
  similarity?: number | null;
  bm25_score?: number;
  rrf_score?: number;
  reranker_score?: number;
  reranker_rank?: number;
  payload: { filename: string; page_number?: number | null; text: string };
};

export type OptimizationSnapshot = {
  query_optimization?: {
    status: string;
    original_question?: string;
    rewritten_query?: string | null;
    effective_queries?: string[];
    fallback_reasons?: string[];
    [key: string]: unknown;
  };
  per_query_retrieval?: {
    query: string;
    results: RetrievalHit[];
    stages: Record<string, RetrievalHit[]>;
    metrics: Record<string, unknown>;
  }[];
  compression?: {
    status: string;
    chunks?: {
      document_id: string;
      chunk_id: string;
      page_number?: number | null;
      original_text: string;
      compressed_text: string;
      removed_sentences?: string[];
      status: string;
      fallback_reason?: string | null;
    }[];
    [key: string]: unknown;
  };
  original_context?: string;
  context?: string;
};

export type AgentStatus =
  | "queued"
  | "running"
  | "completed"
  | "max_steps"
  | "timeout"
  | "repeated_step"
  | "ungrounded_answer"
  | "failed";

export type AgentStep = {
  number: number;
  type: "tool_call" | "final";
  status:
    "succeeded" | "error" | "rejected" | "repeated" | "ungrounded" | "accepted";
  tool: string | null;
  arguments: Record<string, unknown> | null;
  result: Record<string, unknown> | null;
  truncated: boolean;
  error: string | null;
  latency_ms: { model: number | null; execution: number | null } | null;
  created_at: string;
};

export type AgentRun = {
  id: number;
  question: string;
  status: AgentStatus;
  active: boolean;
  complete: boolean;
  stopped_early: boolean;
  answer: string | null;
  answer_source: "model" | "summary" | null;
  error: string | null;
  step_count: number;
  model: string | null;
  latency_ms: number | null;
  limits: { max_steps: number; max_seconds: number };
  created_at: string;
  finished_at: string | null;
  steps?: AgentStep[];
};
