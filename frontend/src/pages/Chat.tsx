import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import ReactMarkdown from "react-markdown";
import {
  Plus,
  Send,
  Copy,
  Bot,
  UserRound,
  MessageSquareText,
  Trash2,
  ChevronLeft,
  ChevronRight,
} from "lucide-react";
import { toast } from "sonner";
import { api, post, display } from "../api";
import type { Conversation, Page, Message } from "../types";
import { Button, Card, Badge } from "../components/ui/primitives";
import { Heading, Loading, ErrorState, Empty } from "../components/shared";
import { Sources } from "../components/Sources";
import { ToolCall } from "../components/ToolCall";
import DocumentSelector from "../components/DocumentSelector";
export default function Chat({ listOnly = false }: { listOnly?: boolean }) {
  const { id } = useParams();
  const navigate = useNavigate();
  const client = useQueryClient();
  const [question, setQuestion] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<Error | null>(null);
  const [selection, setSelection] = useState<string[] | null>(null);
  const [page, setPage] = useState(1);
  const [messagePage, setMessagePage] = useState(1);
  const conversations = useQuery({
    queryKey: ["conversations", page],
    queryFn: () => api<Page<Conversation>>(`/conversations?page=${page}`),
  });
  const messages = useQuery({
    queryKey: ["messages", id, messagePage],
    queryFn: () =>
      api<Page<Message>>(`/conversations/${id}/messages?page=${messagePage}`),
    enabled: !!id,
  });
  async function create() {
    const c = await post<{ data: Conversation }>("/conversations", {
      title: "New conversation",
    });
    void client.invalidateQueries({ queryKey: ["conversations"] });
    navigate(`/chat/${c.data.id}`);
    setMessagePage(1);
    return c.data.id;
  }
  async function send(e: React.FormEvent) {
    e.preventDefault();
    if (!question.trim() || pending) return;
    setPending(true);
    setError(null);
    try {
      const conv = id || (await create());
      const result = await post<{ data: Message }>(
        `/conversations/${conv}/ask`,
        {
          question,
          tool_routing: true,
          ...(selection === null ? {} : { selected_document_ids: selection }),
        },
      );
      if (result.data.status === "failed") toast.error(result.data.content);
      setQuestion("");
      void client.invalidateQueries({ queryKey: ["messages", String(conv)] });
      void client.invalidateQueries({ queryKey: ["dashboard"] });
      void client.invalidateQueries({ queryKey: ["conversations"] });
    } catch (e) {
      setError(e as Error);
    } finally {
      setPending(false);
    }
  }
  async function remove(conv: Conversation) {
    if (!window.confirm(`Delete conversation “${conv.title}”?`)) return;
    try {
      await api(`/conversations/${conv.id}`, { method: "DELETE" });
      void client.invalidateQueries({ queryKey: ["conversations"] });
      void client.invalidateQueries({ queryKey: ["dashboard"] });
      if (String(conv.id) === id) navigate("/chat");
    } catch (e) {
      toast.error((e as Error).message);
    }
  }
  const convList = (
    <>
      {conversations.isPending ? (
        <Loading />
      ) : conversations.error ? (
        <ErrorState error={conversations.error} />
      ) : conversations.data.data.length ? (
        conversations.data.data.map((c) => (
          <div
            className={`conversation-row ${String(c.id) === id ? "selected" : ""}`}
            key={c.id}
          >
            <Link to={`/chat/${c.id}`} onClick={() => setMessagePage(1)}>
              <MessageSquareText size={17} />
              <span>
                <strong>{c.title}</strong>
                <small>{new Date(c.updated_at).toLocaleString()}</small>
              </span>
            </Link>
            <Button
              variant="ghost"
              aria-label={`Delete conversation ${c.id}`}
              onClick={() => void remove(c)}
            >
              <Trash2 size={14} />
            </Button>
          </div>
        ))
      ) : (
        <Empty title="No conversations yet" />
      )}
      <div className="pagination">
        <Button
          variant="ghost"
          aria-label="Previous conversations"
          disabled={page === 1}
          onClick={() => setPage(page - 1)}
        >
          <ChevronLeft size={15} />
        </Button>
        <span>{page}</span>
        <Button
          variant="ghost"
          aria-label="Next conversations"
          disabled={page >= (conversations.data?.last_page || 1)}
          onClick={() => setPage(page + 1)}
        >
          <ChevronRight size={15} />
        </Button>
      </div>
    </>
  );
  return (
    <>
      <Heading
        eyebrow="GROUNDED CONVERSATIONS"
        title={listOnly ? "Conversations" : "AI Chat"}
        description={
          listOnly
            ? "Your saved questions, answers, and original sources."
            : "Ask your documents. Every grounded answer comes with sources."
        }
        action={
          <Button
            disabled={pending}
            onClick={() => void create().catch((e) => toast.error(e.message))}
          >
            <Plus size={16} />
            New conversation
          </Button>
        }
      />
      {listOnly ? (
        <Card>{convList}</Card>
      ) : (
        <Card className="chat-layout">
          <aside className="conversation-sidebar">
            <h3>Recent conversations</h3>
            {convList}
          </aside>
          <div className="chat-main">
            <div className="chat-toolbar">
              <span>
                <span className="local-dot" />
                Document-grounded answers
              </span>
              <Badge>Single-turn RAG</Badge>
            </div>
            <div className="message-list">
              {messages.isPending && id ? (
                <Loading />
              ) : messages.error ? (
                <ErrorState error={messages.error} />
              ) : !messages.data?.data.length ? (
                <div className="chat-empty">
                  <span className="chat-symbol">
                    <Bot size={32} />
                  </span>
                  <h2>What would you like to know?</h2>
                  <p className="muted">
                    Ask a question about your indexed documents.
                    <br />
                    You’ll get an answer with sources to explore.
                  </p>
                  <Button
                    variant="outline"
                    onClick={() =>
                      setQuestion(
                        "How many paid vacation days do employees receive?",
                      )
                    }
                  >
                    What does our leave policy say?
                  </Button>
                </div>
              ) : (
                messages.data.data.map((m) => (
                  <article key={m.id} className={`message message-${m.role}`}>
                    <span className="message-avatar">
                      {m.role === "user" ? (
                        <UserRound size={17} />
                      ) : (
                        <Bot size={19} />
                      )}
                    </span>
                    <div className="message-content">
                      <div className="message-meta">
                        <strong>
                          {m.role === "user" ? "You" : "Knowledge Hub"}
                        </strong>
                        {m.role === "assistant" && (
                          <Badge className={`status-${m.status}`}>
                            {m.status.replaceAll("_", " ")}
                          </Badge>
                        )}
                        <small>
                          {new Date(m.created_at).toLocaleTimeString()}
                        </small>
                      </div>
                      <div className="markdown">
                        <ReactMarkdown>{m.content}</ReactMarkdown>
                      </div>
                      {m.sources?.length > 0 && <Sources sources={m.sources} />}
                      {m.role === "assistant" && <ToolCall tool={m.tool} />}
                      {m.role === "assistant" && (
                        <div className="message-metrics">
                          <Button
                            variant="ghost"
                            aria-label="Copy answer"
                            onClick={() =>
                              void navigator.clipboard
                                .writeText(m.content)
                                .then(() => toast.success("Answer copied."))
                                .catch(() =>
                                  toast.error("Clipboard unavailable."),
                                )
                            }
                          >
                            <Copy size={13} />
                            Copy
                          </Button>
                          <span>
                            {display(m.metrics?.execution_ms, " ms")} ·{" "}
                            {m.model || "Generation not reported"}
                          </span>
                        </div>
                      )}
                    </div>
                  </article>
                ))
              )}
              {pending && (
                <div role="status" className="thinking">
                  <span className="spinner" />
                  Retrieving sources and preparing an answer…
                </div>
              )}
            </div>
            {messages.data && (messages.data.meta?.last_page || 1) > 1 && (
              <div className="pagination">
                <Button
                  variant="ghost"
                  disabled={messagePage === 1}
                  onClick={() => setMessagePage(messagePage - 1)}
                >
                  Earlier
                </Button>
                <span>Page {messagePage}</span>
                <Button
                  variant="ghost"
                  disabled={messagePage >= messages.data.meta!.last_page}
                  onClick={() => setMessagePage(messagePage + 1)}
                >
                  Later
                </Button>
              </div>
            )}
            <form className="chat-composer" onSubmit={(e) => void send(e)}>
              <DocumentSelector value={selection} onChange={setSelection} />
              {error && <ErrorState error={error} />}
              <div className="composer-input">
                <textarea
                  aria-label="Your question"
                  placeholder="Ask a question about your documents…"
                  maxLength={4000}
                  required
                  value={question}
                  onChange={(e) => setQuestion(e.target.value)}
                  disabled={pending}
                />
                <Button
                  aria-label="Send question"
                  disabled={pending || !question.trim()}
                >
                  <Send size={18} />
                </Button>
              </div>
              <small className="muted">
                Answers use selected documents only. Previous messages are not
                sent to the model.
              </small>
            </form>
          </div>
        </Card>
      )}
    </>
  );
}
