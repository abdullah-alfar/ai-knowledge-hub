import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import {
  ArrowUpRight,
  FileText,
  MessageSquareText,
  FlaskConical,
  ArrowRight,
} from "lucide-react";
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
  AreaChart,
  Area,
  PieChart,
  Pie,
  Cell,
  Legend,
} from "recharts";
import { api, display } from "../api";
import { useAuth } from "../auth";
import type { Dashboard } from "../types";
import { Button, Card, Badge } from "../components/ui/primitives";
import {
  Heading,
  Loading,
  ErrorState,
  Stat,
  Empty,
} from "../components/shared";
export function Charts({ data }: { data: Dashboard }) {
  const colors = [
    "#247866",
    "#5ba897",
    "#a3c9bf",
    "#e4ab57",
    "#d67070",
    "#8b89b1",
  ];
  const status = Object.entries(data.documents.statuses).map(
    ([name, value]) => ({ name, value }),
  );
  return (
    <div className="charts-grid">
      <Card>
        <h3>Document indexing</h3>
        <p className="muted text-sm">Current status across your library</p>
        {status.length ? (
          <div className="chart">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  isAnimationActive={false}
                  data={status}
                  dataKey="value"
                  nameKey="name"
                  innerRadius={55}
                  outerRadius={78}
                  paddingAngle={4}
                >
                  {status.map((s, i) => (
                    <Cell key={s.name} fill={colors[i % colors.length]} />
                  ))}
                </Pie>
                <Tooltip />
                <Legend />
              </PieChart>
            </ResponsiveContainer>
          </div>
        ) : (
          <Empty title="No documents yet" />
        )}
      </Card>
      <Card>
        <h3>Question activity</h3>
        <p className="muted text-sm">Saved questions by day</p>
        {data.activity.length ? (
          <div className="chart">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={data.activity}>
                <CartesianGrid vertical={false} strokeDasharray="3 3" />
                <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                <YAxis allowDecimals={false} width={30} />
                <Tooltip />
                <Area
                  isAnimationActive={false}
                  dataKey="questions"
                  stroke="#247866"
                  fill="#247866"
                  fillOpacity={0.12}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        ) : (
          <Empty title="Your activity starts here" />
        )}
      </Card>
      <Card>
        <h3>Token usage</h3>
        <p className="muted text-sm">
          Provider-reported tokens · missing values are unavailable
        </p>
        {data.activity.some(
          (d) => d.input_tokens != null || d.output_tokens != null,
        ) ? (
          <div className="chart">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.activity}>
                <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                <YAxis width={42} />
                <Tooltip />
                <Legend />
                <Bar
                  isAnimationActive={false}
                  dataKey="input_tokens"
                  name="Input"
                  fill="#247866"
                  radius={[3, 3, 0, 0]}
                />
                <Bar
                  isAnimationActive={false}
                  dataKey="output_tokens"
                  name="Output"
                  fill="#a1cbbf"
                  radius={[3, 3, 0, 0]}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        ) : (
          <Empty title="No reported token usage" />
        )}
      </Card>
      <Card>
        <h3>Response latency</h3>
        <p className="muted text-sm">
          Average measured RAG execution · milliseconds
        </p>
        {data.activity.some((d) => d.execution_ms != null) ? (
          <div className="chart">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={data.activity}>
                <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                <YAxis width={50} />
                <Tooltip />
                <Area
                  isAnimationActive={false}
                  dataKey="execution_ms"
                  name="Execution (ms)"
                  stroke="#7187b5"
                  fill="#7187b5"
                  fillOpacity={0.12}
                  connectNulls={false}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        ) : (
          <Empty title="No execution metrics yet" />
        )}
      </Card>
    </div>
  );
}
export default function Overview() {
  const { user } = useAuth();
  const query = useQuery({
    queryKey: ["dashboard"],
    queryFn: () => api<Dashboard>("/dashboard"),
  });
  if (query.isPending) return <Loading />;
  if (query.error)
    return (
      <ErrorState error={query.error} retry={() => void query.refetch()} />
    );
  const d = query.data;
  return (
    <>
      <Heading
        eyebrow="YOUR KNOWLEDGE WORKSPACE"
        title={`Welcome back, ${user?.name.split(" ")[0]}.`}
        description="A clearer view of your documents, conversations, and AI activity."
        action={
          <Button asChild>
            <Link to="/documents">
              <FileText size={16} />
              Upload a document
            </Link>
          </Button>
        }
      />
      <Card className="welcome-card">
        <div>
          <Badge>DOCUMENTS → ANSWERS</Badge>
          <h2>Your knowledge has a lot to say.</h2>
          <p className="muted">
            Ask a question. Get a grounded answer.
            <br />
            Follow every citation back to its source.
          </p>
          <Button asChild variant="outline">
            <Link to="/chat">
              Start a conversation <ArrowRight size={16} />
            </Link>
          </Button>
        </div>
        <div className="knowledge-illustration" aria-hidden="true">
          <div className="illustration-doc">
            <FileText size={35} />
            <i />
            <i />
            <i />
          </div>
          <span>•••</span>
          <div className="illustration-answer">
            <MessageSquareText size={30} />
            <i />
            <i />
            <small>
              GROUNDED ANSWER <span>✓</span>
            </small>
          </div>
        </div>
      </Card>
      <div className="stats-grid">
        <Stat
          label="Total documents"
          value={d.documents.total}
          note={`${d.documents.statuses.indexed || 0} indexed · ${d.documents.statuses.pending || 0} pending`}
        />
        <Stat
          label="Knowledge chunks"
          value={d.documents.chunks}
          note={`${d.documents.statuses.failed || 0} failed documents`}
        />
        <Stat
          label="Conversations"
          value={d.conversations}
          note={`${d.questions} questions asked`}
        />
        <Stat
          label="Avg. response time"
          value={display(d.averages.execution_ms, " ms")}
          note="Measured RAG execution"
        />
      </div>
      <div className="quick-links">
        <Link to="/chat">
          <MessageSquareText />
          <div>
            <strong>Chat with your documents</strong>
            <span>Answers with sources you can inspect</span>
          </div>
          <ArrowUpRight />
        </Link>
        <Link to="/playground">
          <FlaskConical />
          <div>
            <strong>Look inside the RAG pipeline</strong>
            <span>Explore retrieval, context, and prompts</span>
          </div>
          <ArrowUpRight />
        </Link>
      </div>
      <div className="section-heading">
        <h2>Workspace activity</h2>
        <Link to="/analytics">
          View analytics <ArrowUpRight size={14} />
        </Link>
      </div>
      <Charts data={d} />
      <div className="stats-grid small-stats">
        <Stat
          label="Indexed documents"
          value={d.documents.statuses.indexed || 0}
        />
        <Stat
          label="Pending documents"
          value={d.documents.statuses.pending || 0}
        />
        <Stat label="Input tokens" value={display(d.tokens.input_tokens)} />
        <Stat label="Output tokens" value={display(d.tokens.output_tokens)} />
      </div>
    </>
  );
}
