import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { FlaskConical, Play, Eye } from "lucide-react";
import { api, post, display } from "../api";
import type { Settings, Preview, Message, Conversation } from "../types";
import {
  Button,
  Card,
  Tabs,
  TabsList,
  TabsTrigger,
  TabsContent,
  Badge,
} from "../components/ui/primitives";
import { Heading, ErrorState } from "../components/shared";
import DocumentSelector from "../components/DocumentSelector";
import { Sources } from "../components/Sources";
import RetrievalInspection from "../components/RetrievalInspection";
import OptimizationInspection from "../components/OptimizationInspection";
import ReactMarkdown from "react-markdown";
const schema = z
  .object({
    question: z.string().trim().min(1).max(4000),
    retrieval_strategy: z.enum(["semantic", "bm25", "hybrid"]),
    candidate_top_k: z.number().int().min(1).max(64),
    final_top_k: z.number().int().min(1).max(64),
    bm25_k1: z.number().gt(0).max(10),
    bm25_b: z.number().min(0).max(1),
    rrf_k: z.number().int().min(1).max(10000),
    reranking_enabled: z.boolean(),
    query_rewriting_enabled: z.boolean(),
    multi_query_enabled: z.boolean(),
    query_count: z.number().int().min(1).max(5),
    context_compression_enabled: z.boolean(),
    compression_min_similarity: z.number().min(-1).max(1),
    compression_target_ratio: z.number().gt(0).max(1),
    compression_min_sentences: z.number().int().min(1).max(32),
    min_similarity: z.number().min(-1).max(1),
    max_context_tokens: z.number().int().min(1).max(32768),
    temperature: z.number().min(0).max(2),
    top_p: z.number().gt(0).max(1),
    max_output_tokens: z.number().int().min(1).max(32767),
  })
  .refine((v) => v.candidate_top_k >= v.final_top_k, {
    message: "Must be at least Final Top K",
    path: ["candidate_top_k"],
  });
type Values = z.infer<typeof schema>;
const labels: Record<keyof Values, string> = {
  query_rewriting_enabled: "Enable Query Rewriting",
  multi_query_enabled: "Enable Multi-Query Retrieval",
  query_count: "Number of Queries",
  context_compression_enabled: "Enable Context Compression",
  compression_min_similarity: "Compression Minimum Similarity",
  compression_target_ratio: "Compression Target Ratio",
  compression_min_sentences: "Minimum Selected Sentences",
  question: "Question",
  retrieval_strategy: "Retrieval strategy",
  candidate_top_k: "Candidate Top K",
  final_top_k: "Final Top K",
  bm25_k1: "BM25 k1",
  bm25_b: "BM25 b",
  rrf_k: "RRF k",
  reranking_enabled: "Enable Reranking",
  min_similarity: "Minimum semantic similarity",
  max_context_tokens: "Maximum context tokens",
  temperature: "Temperature",
  top_p: "Top-p",
  max_output_tokens: "Maximum output tokens",
};
const tabs = [
  "Retrieved Chunks",
  "Selected Context",
  "Excluded Chunks",
  "System Prompt",
  "User Prompt",
  "Token Budget",
  "Sources",
  "Raw JSON Response",
];
export default function Playground() {
  const client = useQueryClient();
  const settings = useQuery({
    queryKey: ["settings"],
    queryFn: () => api<Settings>("/settings"),
  });
  const [selected, setSelected] = useState<string[] | null>(null);
  const [conversation, setConversation] = useState<number>();
  const [preview, setPreview] = useState<Preview>();
  const [answer, setAnswer] = useState<Message>();
  const [busy, setBusy] = useState<string>();
  const [error, setError] = useState<Error>();
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    values: settings.data
      ? {
          question: "",
          retrieval_strategy: "semantic",
          candidate_top_k: 20,
          final_top_k: settings.data.top_k ?? 5,
          bm25_k1: 1.5,
          bm25_b: 0.75,
          rrf_k: 60,
          reranking_enabled: false,
          query_rewriting_enabled: false,
          multi_query_enabled: false,
          query_count: 3,
          context_compression_enabled: false,
          compression_min_similarity: 0.35,
          compression_target_ratio: 0.6,
          compression_min_sentences: 2,
          min_similarity: settings.data.min_similarity ?? 0.7,
          max_context_tokens: settings.data.max_context_tokens ?? 2000,
          temperature: settings.data.temperature ?? 0.1,
          top_p: settings.data.top_p ?? 0.9,
          max_output_tokens: settings.data.max_output_tokens ?? 500,
        }
      : undefined,
    defaultValues: {
      question: "",
      retrieval_strategy: "semantic",
      candidate_top_k: 20,
      final_top_k: 5,
      bm25_k1: 1.5,
      bm25_b: 0.75,
      rrf_k: 60,
      reranking_enabled: false,
      query_rewriting_enabled: false,
      multi_query_enabled: false,
      query_count: 3,
      context_compression_enabled: false,
      compression_min_similarity: 0.35,
      compression_target_ratio: 0.6,
      compression_min_sentences: 2,
      min_similarity: 0.7,
      max_context_tokens: 2000,
      temperature: 0.1,
      top_p: 0.9,
      max_output_tokens: 500,
    },
    resetOptions: { keepDirtyValues: true },
  });
  async function run(values: Values, mode: string) {
    setBusy(mode);
    setError(undefined);
    try {
      let id = conversation;
      if (!id) {
        id = (
          await post<{ data: Conversation }>("/conversations", {
            title: "RAG Playground",
          })
        ).data.id;
        setConversation(id);
      }
      const body = {
        ...values,
        ...(selected !== null ? { selected_document_ids: selected } : {}),
      };
      if (mode === "preview") {
        setPreview(await post<Preview>(`/conversations/${id}/preview`, body));
      } else {
        const r = await post<{ data: Message }>(
          `/conversations/${id}/ask`,
          body,
        );
        setAnswer(r.data);
        void client.invalidateQueries({ queryKey: ["dashboard"] });
        void client.invalidateQueries({ queryKey: ["conversations"] });
      }
    } catch (e) {
      setError(e as Error);
    } finally {
      setBusy(undefined);
    }
  }
  const contents: unknown[] = [
    preview?.retrieved_chunks,
    preview?.context,
    preview?.excluded,
    preview?.messages?.find((m) => m.role === "system")?.content,
    preview?.messages?.find((m) => m.role === "user")?.content,
    preview?.token_budget,
    preview?.sources,
    preview,
  ];
  return (
    <>
      <Heading
        eyebrow="LEARN BY LOOKING INSIDE"
        title="RAG Playground"
        description="Follow a question from retrieval to a grounded answer."
      />
      <div className="playground-grid">
        <Card>
          <h3>
            <FlaskConical size={18} /> Pipeline controls
          </h3>
          <form onSubmit={form.handleSubmit((v) => run(v, "generate"))}>
            <label>
              Question
              <textarea
                rows={5}
                placeholder="Ask something in your documents…"
                {...form.register("question")}
              />
            </label>
            <DocumentSelector value={selected} onChange={setSelected} />
            <label>
              Retrieval strategy
              <select {...form.register("retrieval_strategy")}>
                <option value="semantic">Semantic Search</option>
                <option value="bm25">BM25 Search</option>
                <option value="hybrid">Hybrid Search</option>
              </select>
            </label>
            <label>
              <input type="checkbox" {...form.register("reranking_enabled")} />{" "}
              Enable Reranking
            </label>
            <div className="field-grid">
              {(Object.keys(labels) as (keyof Values)[])
                .filter(
                  (k) =>
                    ![
                      "question",
                      "retrieval_strategy",
                      "reranking_enabled",
                      "query_rewriting_enabled",
                      "multi_query_enabled",
                      "query_count",
                      "context_compression_enabled",
                      "compression_min_similarity",
                      "compression_target_ratio",
                      "compression_min_sentences",
                    ].includes(k),
                )
                .map((k) => (
                  <label key={k}>
                    {labels[k]}
                    <input
                      type="number"
                      step={
                        k === "bm25_b" ||
                        k === "bm25_k1" ||
                        k === "min_similarity" ||
                        k === "temperature" ||
                        k === "top_p"
                          ? "0.01"
                          : "1"
                      }
                      {...form.register(k, { valueAsNumber: true })}
                    />
                  </label>
                ))}
            </div>
            <fieldset>
              <legend>Optimization Settings</legend>
              <p className="muted text-sm">
                Optional stages are disabled by default. Query count includes
                the original question.
              </p>
              {(
                [
                  "query_rewriting_enabled",
                  "multi_query_enabled",
                  "context_compression_enabled",
                ] as const
              ).map((k) => (
                <label key={k}>
                  <input type="checkbox" {...form.register(k)} /> {labels[k]}
                </label>
              ))}
              <div className="field-grid">
                {(
                  [
                    "query_count",
                    "compression_min_similarity",
                    "compression_target_ratio",
                    "compression_min_sentences",
                  ] as const
                ).map((k) => (
                  <label key={k}>
                    {labels[k]}
                    <input
                      type="number"
                      step={
                        k === "query_count" || k === "compression_min_sentences"
                          ? 1
                          : 0.01
                      }
                      {...form.register(k, { valueAsNumber: true })}
                    />
                  </label>
                ))}
              </div>
            </fieldset>
            {Object.entries(form.formState.errors).map(([k, v]) => (
              <p className="field-error" key={k}>
                {labels[k as keyof Values]}: {v.message}
              </p>
            ))}
            <div className="button-stack">
              <Button
                type="button"
                variant="outline"
                disabled={!!busy}
                onClick={() =>
                  void form.handleSubmit((v) => run(v, "preview"))()
                }
              >
                <Eye size={16} />
                {busy === "preview" ? "Retrieving…" : "Preview RAG Prompt"}
              </Button>
              <Button disabled={!!busy}>
                <Play size={16} />
                {busy === "generate" ? "Generating…" : "Generate Answer"}
              </Button>
            </div>
            <p className="muted text-xs">
              Preview may call query optimization, but never generates a final
              answer. Generation saves a question and answer in Conversations.
            </p>
          </form>
        </Card>
        <div className="playground-results">
          <Card>
            <h3>Pipeline execution</h3>
            <div className="pipeline">
              {[
                "Original Question / Optional Query Optimization",
                "Semantic / BM25",
                "RRF (Hybrid)",
                "Candidates / Optional Reranking",
                "Final Chunks",
                "Optional Compression / Context Builder",
                "Prompt Builder",
                "LLM",
                "Answer Validation",
              ].map((s, i) => (
                <span key={s}>
                  {s}
                  {i < 8 ? " →" : ""}
                </span>
              ))}
            </div>
            <p className="muted text-sm">
              Preview stops at Prompt Builder. Step timing is shown only when
              measured by the backend.
            </p>
            {preview?.metrics && (
              <div className="metric-row">
                {[
                  "embedding_ms",
                  "semantic_retrieval_ms",
                  "bm25_ms",
                  "rrf_ms",
                  "rerank_ms",
                  "reranker_load_ms",
                  "total_retrieval_ms",
                  "execution_ms",
                ].map((k) => (
                  <Badge key={k}>
                    {k}:{" "}
                    {display(preview.metrics?.[k] as number | undefined, " ms")}
                  </Badge>
                ))}
              </div>
            )}
          </Card>
          {error && <ErrorState error={error} />}
          {preview && <OptimizationInspection snapshot={preview} />}
          {preview?.retrieval_stages && (
            <RetrievalInspection stages={preview.retrieval_stages} />
          )}
          <Card>
            <h3>
              Prompt inspection <Badge>PREVIEW SNAPSHOT</Badge>
            </h3>
            <p className="muted text-sm">
              Run Preview to inspect its retrieval and prompt. Generate performs
              a separate retrieval; its answer and actual metrics appear below.
            </p>
            <Tabs defaultValue={tabs[0]}>
              <TabsList>
                {tabs.map((t) => (
                  <TabsTrigger key={t} value={t}>
                    {t}
                  </TabsTrigger>
                ))}
              </TabsList>
              {tabs.map((t, i) => (
                <TabsContent key={t} value={t} aria-label={t}>
                  {preview ? (
                    i === 6 ? (
                      <Sources sources={preview.sources} />
                    ) : (
                      <pre>
                        {typeof contents[i] === "string"
                          ? (contents[i] as string)
                          : JSON.stringify(
                              contents[i] ?? "Unavailable",
                              null,
                              2,
                            )}
                      </pre>
                    )
                  ) : (
                    <div className="empty">
                      <Eye />
                      <h3>Inspect before you generate</h3>
                      <p>
                        Choose documents, enter a question, and preview the
                        prompt.
                      </p>
                    </div>
                  )}
                </TabsContent>
              ))}
            </Tabs>
            <p className="muted text-xs">
              Token Budget contains estimates used to fit the prompt. These are
              separate from provider-reported input/output tokens.
            </p>
          </Card>
          {answer && (
            <Card className="answer-card">
              <div className="section-heading">
                <h3>Generated answer</h3>
                <Badge>{answer.status}</Badge>
              </div>
              <div className="markdown">
                <ReactMarkdown>{answer.content}</ReactMarkdown>
              </div>
              <Sources sources={answer.sources} />
              {answer.metrics && (
                <OptimizationInspection
                  snapshot={{
                    ...answer.metrics.inspection,
                    query_optimization: answer.metrics.optimization,
                    compression: answer.metrics.compression,
                  }}
                />
              )}
              <h4>Actual provider / execution metrics</h4>
              <pre>{JSON.stringify(answer.metrics, null, 2)}</pre>
            </Card>
          )}
        </div>
      </div>
    </>
  );
}
