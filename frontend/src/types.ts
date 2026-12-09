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
  created_at: string;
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
export type Preview = {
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
