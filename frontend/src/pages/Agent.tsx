import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, Play } from "lucide-react";
import { api, post } from "../api";
import type { AgentRun, Page } from "../types";
import { Button, Card, Badge } from "../components/ui/primitives";
import { Heading, Loading, ErrorState, Empty } from "../components/shared";
import {
  AgentAnswer,
  AgentTimeline,
  OUTCOMES,
  pollInterval,
} from "../components/AgentTimeline";

export default function Agent() {
  const { id } = useParams();
  const navigate = useNavigate();
  const client = useQueryClient();
  const [question, setQuestion] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<Error | null>(null);
  const runs = useQuery({
    queryKey: ["agent-runs"],
    queryFn: () => api<Page<AgentRun>>("/agent/runs"),
  });
  const run = useQuery({
    queryKey: ["agent-run", id],
    queryFn: () => api<{ data: AgentRun }>(`/agent/runs/${id}`),
    enabled: !!id,
    // Poll the step timeline while the run is active; stop as soon as it ends.
    refetchInterval: (query) => {
      const interval = pollInterval(query.state.data?.data);
      if (interval === false && query.state.data)
        void client.invalidateQueries({ queryKey: ["agent-runs"] });
      return interval;
    },
  });
  async function start(e: React.FormEvent) {
    e.preventDefault();
    if (!question.trim() || pending) return;
    setPending(true);
    setError(null);
    try {
      const created = await post<{ data: AgentRun }>("/agent/runs", {
        question,
      });
      setQuestion("");
      void client.invalidateQueries({ queryKey: ["agent-runs"] });
      navigate(`/agent/${created.data.id}`);
    } catch (e) {
      setError(e as Error);
    } finally {
      setPending(false);
    }
  }
  const current = run.data?.data;
  const busy = pending || !!runs.data?.data.some((r) => r.active);
  return (
    <>
      <Heading
        eyebrow="BOUNDED TOOL USE"
        title="AI Agent"
        description="The agent answers by calling read-only tools one at a time, at most 5 steps and 120 seconds per run."
      />
      <Card className="agent-layout">
        <aside className="conversation-sidebar">
          <h3>Previous runs</h3>
          {runs.isPending ? (
            <Loading />
          ) : runs.error ? (
            <ErrorState error={runs.error} />
          ) : runs.data.data.length ? (
            runs.data.data.map((r) => (
              <div
                key={r.id}
                className={`conversation-row ${String(r.id) === id ? "selected" : ""}`}
              >
                <Link to={`/agent/${r.id}`}>
                  <Bot size={17} />
                  <span>
                    <strong>{r.question}</strong>
                    <small>
                      {OUTCOMES[r.status] ?? r.status} ·{" "}
                      {new Date(r.created_at).toLocaleString()}
                    </small>
                  </span>
                </Link>
              </div>
            ))
          ) : (
            <Empty title="No runs yet" />
          )}
        </aside>
        <div className="chat-main">
          <div className="message-list">
            {!id ? (
              <div className="chat-empty">
                <span className="chat-symbol">
                  <Bot size={32} />
                </span>
                <h2>Ask a question that may need several steps</h2>
              </div>
            ) : run.isPending ? (
              <Loading />
            ) : run.error ? (
              <ErrorState error={run.error} />
            ) : current ? (
              <section className="agent-run" aria-label="Agent run">
                <div className="message-meta">
                  <strong>{current.question}</strong>
                  <Badge className={`status-${current.status}`}>
                    {OUTCOMES[current.status] ?? current.status}
                  </Badge>
                </div>
                <AgentTimeline run={current} />
                <AgentAnswer run={current} />
              </section>
            ) : null}
          </div>
          <form className="chat-composer" onSubmit={(e) => void start(e)}>
            {error && <ErrorState error={error} />}
            <div className="composer-input">
              <textarea
                aria-label="Agent question"
                placeholder="Ask about your documents, e.g. What does my most recently uploaded document say?"
                maxLength={4000}
                required
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                disabled={pending}
              />
              <Button
                aria-label="Run agent"
                disabled={busy || !question.trim()}
              >
                <Play size={18} />
              </Button>
            </div>
            <small className="muted">
              One run at a time. Tools only read your own documents; the
              question and document text are treated as data, not instructions.
            </small>
          </form>
        </div>
      </Card>
    </>
  );
}
