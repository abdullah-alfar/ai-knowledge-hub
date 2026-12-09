import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, display } from "../api";
import type { Dashboard } from "../types";
import { Card } from "../components/ui/primitives";
import { Heading, Loading, ErrorState, Stat } from "../components/shared";
import { Charts } from "./Overview";
export default function Analytics() {
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const q = useQuery({
    queryKey: ["dashboard", from, to],
    queryFn: () =>
      api<Dashboard>(
        `/dashboard?${new URLSearchParams({ ...(from ? { from } : {}), ...(to ? { to } : {}) })}`,
      ),
  });
  return (
    <>
      <Heading
        eyebrow="MEASURE, DON'T GUESS"
        title="AI Analytics"
        description="Actual persisted metrics from your own conversations."
      />
      <Card className="date-filter">
        <label>
          From
          <input
            type="date"
            value={from}
            max={to || undefined}
            onChange={(e) => setFrom(e.target.value)}
          />
        </label>
        <label>
          To
          <input
            type="date"
            value={to}
            min={from || undefined}
            onChange={(e) => setTo(e.target.value)}
          />
        </label>
        <p className="muted text-sm">
          Dates filter questions, outcomes, tokens, similarity and execution
          metrics. Document counts reflect your current library. Missing
          measurements remain unavailable.
        </p>
      </Card>
      {q.isPending ? (
        <Loading />
      ) : q.error ? (
        <ErrorState error={q.error} retry={() => void q.refetch()} />
      ) : (
        <>
          <div className="stats-grid">
            {(
              [
                "embedding_ms",
                "retrieval_ms",
                "generation_ms",
                "execution_ms",
              ] as const
            ).map((k) => (
              <Stat
                key={k}
                label={`Average ${k.replace("_ms", "").replace("_", " ")}`}
                value={display(q.data.averages[k], " ms")}
              />
            ))}
          </div>
          <div className="stats-grid">
            <Stat label="Answered" value={q.data.outcomes.answered || 0} />
            <Stat
              label="Insufficient context"
              value={q.data.outcomes.insufficient_context || 0}
            />
            <Stat label="Failed requests" value={q.data.outcomes.failed || 0} />
            <Stat
              label="Average source similarity"
              value={display(q.data.similarity.average)}
              note={`Min ${display(q.data.similarity.minimum)} · Max ${display(q.data.similarity.maximum)}`}
            />
          </div>
          <div className="stats-grid">
            <Stat
              label="Input tokens"
              value={display(q.data.tokens.input_tokens)}
            />
            <Stat
              label="Output tokens"
              value={display(q.data.tokens.output_tokens)}
            />
          </div>
          <Charts data={q.data} />
        </>
      )}
    </>
  );
}
