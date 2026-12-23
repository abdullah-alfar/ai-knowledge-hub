import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  CartesianGrid,
  LabelList,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api } from "../api";
import {
  STAGES,
  chartPoints,
  failures,
  ms,
  percent,
  score,
  type Aggregate,
  type CaseResult,
  type Run,
  type RunSummary,
  type Stage,
} from "../evaluation";
import { Badge, Card } from "../components/ui/primitives";
import { Empty, ErrorState, Heading, Loading } from "../components/shared";

const COLUMNS: [keyof Aggregate, string][] = [
  ["answer_correctness", "Answer correctness"],
  ["recall_at_k", "Recall@k"],
  ["precision_at_k", "Precision@k"],
  ["mrr", "MRR"],
  ["context_recall", "Context recall"],
  ["correct_refusal_rate", "Correct refusals"],
  ["wrong_refusal_rate", "Wrong refusals"],
  ["citation_validity", "Citation validity"],
  ["citation_support", "Citation support"],
];
const TIMINGS = [
  "optimization_ms",
  "embedding_ms",
  "retrieval_ms",
  "rerank_ms",
  "compression_ms",
  "generation_ms",
  "pipeline_ms",
];

export default function Evaluation() {
  const [selected, setSelected] = useState<string>();
  const runs = useQuery({
    queryKey: ["evaluation-runs"],
    queryFn: () => api<{ runs: RunSummary[] }>("/evaluation/runs"),
  });
  const runId = selected ?? runs.data?.runs[0]?.run_id;
  const run = useQuery({
    queryKey: ["evaluation-run", runId],
    queryFn: () => api<Run>(`/evaluation/runs/${runId}`, { timeoutMs: 60_000 }),
    enabled: Boolean(runId),
  });
  return (
    <>
      <Heading
        eyebrow="OFFLINE BENCHMARK"
        title="Evaluation"
        description="Read-only results of CLI benchmark runs on the fictional evaluation corpus."
      />
      <Card className="stack">
        <p className="muted text-sm">
          Answer correctness is string-based matching of expected facts, not a
          full factual judge. Each average shows how many cases it covers (n);
          metrics that do not apply are shown as n/a, never zero. With 30 cases,
          small differences between configurations are not conclusive.
        </p>
        {runs.isPending ? (
          <Loading />
        ) : runs.error ? (
          <ErrorState error={runs.error} retry={() => void runs.refetch()} />
        ) : !runs.data.runs.length ? (
          <Empty title="No benchmark runs yet">
            Run examples/run_benchmark.py in the Python service.
          </Empty>
        ) : (
          <label>
            Run
            <select
              aria-label="Benchmark run"
              value={runId}
              onChange={(e) => setSelected(e.target.value)}
            >
              {runs.data.runs.map((r) => (
                <option key={r.run_id} value={r.run_id}>
                  {r.run_id} · {r.status} · {r.case_results} results
                  {r.judge_available ? " · judged" : ""}
                </option>
              ))}
            </select>
          </label>
        )}
      </Card>
      {runId &&
        (run.isPending ? (
          <Loading />
        ) : run.error ? (
          <ErrorState error={run.error} retry={() => void run.refetch()} />
        ) : (
          <RunView key={run.data.run_id} run={run.data} />
        ))}
    </>
  );
}

function RunView({ run }: { run: Run }) {
  const [stage, setStage] = useState<Stage | "all">("all");
  const [config, setConfig] = useState<string>("all");
  const [open, setOpen] = useState<CaseResult>();
  const label = Object.fromEntries(
    run.configurations.map((c) => [c.name, c.label]),
  );
  const list = failures(run.results, stage, config);
  const categories = [...new Set(run.results.map((r) => r.category))];
  return (
    <>
      <RunSettings run={run} />
      <Card>
        <h2>Configuration comparison</h2>
        <div className="table-wrap">
          <table aria-label="Configuration comparison">
            <thead>
              <tr>
                <th>Configuration</th>
                {COLUMNS.map(([, title]) => (
                  <th key={title}>{title}</th>
                ))}
                <th>Median latency</th>
                <th>p95 latency</th>
                <th>Errors</th>
                {run.judge && <th>Faithfulness (judge estimate)</th>}
                {run.judge && <th>Relevance (judge estimate)</th>}
              </tr>
            </thead>
            <tbody>
              {run.configurations
                .filter((c) => run.aggregates[c.name])
                .map((c) => {
                  const a = run.aggregates[c.name];
                  const j = run.judge?.aggregates[c.name];
                  return (
                    <tr key={c.name}>
                      <td>{c.label}</td>
                      {COLUMNS.map(([key]) => {
                        const v = a[key] as { mean: number | null; n: number };
                        return (
                          <td key={key}>
                            {key === "mrr" ? score(v.mean) : percent(v.mean)}{" "}
                            <small>n={v.n}</small>
                          </td>
                        );
                      })}
                      <td>{ms(a.latency_ms.median)}</td>
                      <td>{ms(a.latency_ms.p95)}</td>
                      <td>{a.errors}</td>
                      {run.judge && (
                        <td>
                          {score(j?.faithfulness.mean)}{" "}
                          <small>
                            n={j?.faithfulness.n ?? 0}, unknown=
                            {j?.faithfulness.unknown ?? 0}
                          </small>
                        </td>
                      )}
                      {run.judge && (
                        <td>
                          {score(j?.answer_relevance.mean)}{" "}
                          <small>
                            n={j?.answer_relevance.n ?? 0}, unknown=
                            {j?.answer_relevance.unknown ?? 0}
                          </small>
                        </td>
                      )}
                    </tr>
                  );
                })}
            </tbody>
          </table>
        </div>
        {run.judge && (
          <p className="muted text-sm">
            {run.judge.disclaimer} Rubric {run.judge.rubric_version}.
          </p>
        )}
      </Card>
      <div className="charts-grid">
        <Card>
          <h2>Quality vs latency</h2>
          <p className="muted text-sm">
            Answer correctness (%) against median end-to-end latency (s) per
            configuration.
          </p>
          <div className="chart" aria-label="Quality versus latency chart">
            <ResponsiveContainer width="100%" height="100%">
              <ScatterChart margin={{ top: 16, right: 24, bottom: 8 }}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis
                  type="number"
                  dataKey="latency"
                  name="Median latency"
                  unit=" s"
                />
                <YAxis
                  type="number"
                  dataKey="correctness"
                  name="Answer correctness"
                  unit="%"
                  domain={[0, 100]}
                />
                <Tooltip />
                <Scatter data={chartPoints(run)} fill="var(--accent)">
                  <LabelList dataKey="name" position="top" fontSize={10} />
                </Scatter>
              </ScatterChart>
            </ResponsiveContainer>
          </div>
        </Card>
        <Card>
          <h2>Correct cases by category</h2>
          <div className="table-wrap">
            <table aria-label="Correct cases by category">
              <thead>
                <tr>
                  <th>Category</th>
                  {run.configurations.map((c) => (
                    <th key={c.name}>{c.label}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {categories.map((cat) => (
                  <tr key={cat}>
                    <td>{cat}</td>
                    {run.configurations.map((c) => {
                      const v = run.aggregates[c.name]?.by_category[cat];
                      return (
                        <td key={c.name}>
                          {v ? `${v.correct}/${v.cases}` : "n/a"}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      </div>
      <Card>
        <h2>Failures by stage</h2>
        <div className="field-grid">
          <label>
            Stage
            <select
              aria-label="Failure stage"
              value={stage}
              onChange={(e) => setStage(e.target.value as Stage | "all")}
            >
              <option value="all">All stages</option>
              {STAGES.map((s) => (
                <option key={s} value={s}>
                  {s} (
                  {
                    run.results.filter(
                      (r) =>
                        r.failure_stage === s &&
                        (config === "all" || r.config === config),
                    ).length
                  }
                  )
                </option>
              ))}
            </select>
          </label>
          <label>
            Configuration
            <select
              aria-label="Failure configuration"
              value={config}
              onChange={(e) => setConfig(e.target.value)}
            >
              <option value="all">All configurations</option>
              {run.configurations.map((c) => (
                <option key={c.name} value={c.name}>
                  {c.label}
                </option>
              ))}
            </select>
          </label>
        </div>
        {list.length ? (
          <div className="table-wrap">
            <table aria-label="Failed cases">
              <thead>
                <tr>
                  <th>Configuration</th>
                  <th>Case</th>
                  <th>Category</th>
                  <th>Stage</th>
                  <th>Status</th>
                  <th>Question</th>
                </tr>
              </thead>
              <tbody>
                {list.map((r) => (
                  <tr key={`${r.config}/${r.case_id}`}>
                    <td>{label[r.config] ?? r.config}</td>
                    <td>
                      <button
                        className="link-button"
                        onClick={() => setOpen(r)}
                        aria-label={`Open ${r.config} ${r.case_id}`}
                      >
                        {r.case_id}
                      </button>
                    </td>
                    <td>{r.category}</td>
                    <td>
                      <Badge>{r.failure_stage}</Badge>
                    </td>
                    <td>{r.status ?? "error"}</td>
                    <td>{r.question}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty title="No failed cases for this filter" />
        )}
      </Card>
      {open && (
        <CaseView
          result={open}
          label={label[open.config] ?? open.config}
          close={() => setOpen(undefined)}
        />
      )}
    </>
  );
}

function RunSettings({ run }: { run: Run }) {
  const shared = run.settings.shared_request ?? {};
  const generation = run.settings.generation ?? {};
  return (
    <Card>
      <h2>Run settings</h2>
      <p>
        <Badge>{run.status}</Badge>{" "}
        <Badge>
          {run.dataset.reviewed} of {run.dataset.case_count} cases reviewed
        </Badge>{" "}
        {run.dataset.unreviewed > 0 && (
          <span className="muted text-sm">
            {run.dataset.unreviewed} labels are not yet human-reviewed.
          </span>
        )}
      </p>
      <dl className="settings-list">
        <dt>Run</dt>
        <dd>
          {run.run_id} · {run.created_at}
        </dd>
        <dt>Git commit</dt>
        <dd>
          {run.git.commit ?? "unknown"}
          {run.git.dirty ? " (uncommitted changes)" : ""}
        </dd>
        <dt>Dataset</dt>
        <dd>
          {run.dataset.version} · sha256 {run.dataset.sha256.slice(0, 12)}
        </dd>
        <dt>Corpus</dt>
        <dd>
          {run.corpus.documents} documents · {run.corpus.chunks} chunks ·{" "}
          {run.corpus.collection} · sha256 {run.corpus.sha256.slice(0, 12)}
        </dd>
        {Object.entries(run.models).map(([role, model]) => (
          <div key={role} className="contents">
            <dt>{role} model</dt>
            <dd>
              {model.name}
              {model.digest ? ` · ${model.digest.slice(0, 12)}` : ""}
              {model.resolved_commit
                ? ` · ${model.resolved_commit.slice(0, 12)}`
                : ""}
            </dd>
          </div>
        ))}
        <dt>Prompt versions</dt>
        <dd>{Object.values(run.prompt_versions).join(" · ")}</dd>
        <dt>Shared request</dt>
        <dd>
          {Object.entries(shared)
            .map(([k, v]) => `${k}=${String(v)}`)
            .join(", ")}
        </dd>
        <dt>Generation</dt>
        <dd>
          {Object.entries(generation)
            .map(([k, v]) => `${k}=${String(v)}`)
            .join(", ")}
        </dd>
        {run.cold_start && (
          <>
            <dt>Cold model load</dt>
            <dd>
              embedding{" "}
              {ms(run.cold_start.embedding?.ollama_load_ms as number | null)} ·
              generation{" "}
              {ms(run.cold_start.generation?.ollama_load_ms as number | null)} ·
              reranker {ms(run.cold_start.reranker?.load_ms as number | null)}{" "}
              (excluded from latency)
            </dd>
          </>
        )}
      </dl>
    </Card>
  );
}

function CaseView({
  result,
  label,
  close,
}: {
  result: CaseResult;
  label: string;
  close: () => void;
}) {
  return (
    <Card aria-label="Case detail" role="region" className="stack">
      <div className="table-toolbar">
        <h2>
          {result.case_id} · {label}
        </h2>
        <button className="link-button" onClick={close}>
          Close
        </button>
      </div>
      <p>
        <strong>Question:</strong> {result.question}
      </p>
      <p>
        <strong>Failure stage:</strong> {result.failure_stage ?? "none"} ·{" "}
        <strong>Expected:</strong> {result.expected_status} ·{" "}
        <strong>Actual:</strong> {result.status ?? "error"}
      </p>
      <p>
        <strong>Expected facts:</strong>{" "}
        {result.expected_facts.length
          ? result.expected_facts
              .map((f) => `${f.description} [${f.variants.join(" | ")}]`)
              .join("; ")
          : "none (the system should abstain)"}
      </p>
      <p>
        <strong>Actual answer:</strong>{" "}
        {result.raw_answer ?? result.answer ?? result.error ?? "none"}
      </p>
      {result.optimization?.effective_queries && (
        <p className="muted text-sm">
          Effective queries ({result.optimization.status}):{" "}
          {result.optimization.effective_queries.join(" · ")}
        </p>
      )}
      <h3>Retrieved chunks</h3>
      <div className="table-wrap">
        <table aria-label="Retrieved chunks">
          <thead>
            <tr>
              <th>Rank</th>
              <th>Document</th>
              <th>Relevant</th>
              <th>Cosine</th>
              <th>BM25</th>
              <th>RRF</th>
              <th>Reranker</th>
              <th>Text</th>
            </tr>
          </thead>
          <tbody>
            {(result.retrieved ?? []).map((c) => (
              <tr key={c.chunk_id}>
                <td>{c.rank}</td>
                <td>{c.document_id}</td>
                <td>{c.relevant ? "yes" : "no"}</td>
                <td>{score(c.similarity)}</td>
                <td>{score(c.bm25_score)}</td>
                <td>{score(c.rrf_score)}</td>
                <td>{score(c.reranker_score)}</td>
                <td>{c.text}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <h3>Final context</h3>
      {(result.context ?? []).length ? (
        <ol>
          {result.context!.map((s) => (
            <li key={s.chunk_id}>
              [{s.source_id}] {s.document_id}
              {s.compressed ? " (compressed)" : ""}: {s.context_text}
            </li>
          ))}
        </ol>
      ) : (
        <p className="muted">No context was supplied.</p>
      )}
      <h3>Stage timings</h3>
      <table aria-label="Stage timings">
        <tbody>
          {TIMINGS.map((k) => (
            <tr key={k}>
              <td>{k.replace("_ms", "")}</td>
              <td>{ms(result.timings?.[k])}</td>
            </tr>
          ))}
          <tr>
            <td>wall clock</td>
            <td>{ms(result.wall_ms)}</td>
          </tr>
        </tbody>
      </table>
    </Card>
  );
}
