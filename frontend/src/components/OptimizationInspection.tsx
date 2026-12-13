import type { OptimizationSnapshot } from "../types";
import { Card, Badge } from "./ui/primitives";
import RetrievalInspection from "./RetrievalInspection";

export default function OptimizationInspection({
  snapshot,
}: {
  snapshot: OptimizationSnapshot;
}) {
  const optimization = snapshot.query_optimization;
  const compression = snapshot.compression;
  if (!optimization && !compression) return null;
  return (
    <Card>
      <h3>Query optimization and context compression</h3>
      <p>
        Query optimization:{" "}
        <Badge>{optimization?.status ?? "Unavailable"}</Badge>
      </p>
      <p>Original question: {optimization?.original_question}</p>
      <p>Rewritten query: {optimization?.rewritten_query ?? "Unavailable"}</p>
      <h4>Generated alternative queries</h4>
      <pre>
        {JSON.stringify(optimization?.generated_queries ?? [], null, 2)}
      </pre>
      <h4>Effective retrieval queries</h4>
      <ol>
        {optimization?.effective_queries?.map((query, i) => (
          <li key={i}>{query}</li>
        ))}
      </ol>
      {optimization?.fallback_reasons?.map((reason, i) => (
        <p key={i} className="muted">
          Fallback: {reason}
        </p>
      ))}
      {snapshot.per_query_retrieval?.map((query, i) => (
        <details key={i}>
          <summary>
            Query {i + 1}: {query.query}
          </summary>
          <RetrievalInspection stages={query.stages} />
          <pre>{JSON.stringify(query.metrics, null, 2)}</pre>
        </details>
      ))}
      <p>
        Compression: <Badge>{compression?.status ?? "Unavailable"}</Badge>
      </p>
      <div className="field-grid">
        <div>
          <h4>Original context</h4>
          <pre>{snapshot.original_context ?? "Unavailable"}</pre>
        </div>
        <div>
          <h4>Selected context</h4>
          <pre>{snapshot.context ?? "Unavailable"}</pre>
        </div>
      </div>
      {compression?.chunks?.map((chunk, i) => (
        <details key={i}>
          <summary>
            Chunk {chunk.chunk_id} · {chunk.status}
          </summary>
          <p>
            Document {chunk.document_id} · page{" "}
            {chunk.page_number ?? "Unavailable"}
          </p>
          <p>{chunk.fallback_reason}</p>
          <div className="field-grid">
            <div>
              <h4>Original source text</h4>
              <pre>{chunk.original_text}</pre>
            </div>
            <div>
              <h4>Compressed source text</h4>
              <pre>{chunk.compressed_text}</pre>
            </div>
          </div>
          <h4>Removed sentences</h4>
          <pre>{chunk.removed_sentences?.join("\n") || "None"}</pre>
        </details>
      ))}
      <h4>Actual optimization and compression metrics</h4>
      <p className="muted">
        Token savings are estimates. Provider token counts, when available, are
        reported separately in usage.
      </p>
      <pre>{JSON.stringify({ optimization, compression }, null, 2)}</pre>
    </Card>
  );
}
