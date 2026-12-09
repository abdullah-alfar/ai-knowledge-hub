import type { RetrievalHit } from "../types";
import {
  Card,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
} from "./ui/primitives";
const stages = {
  semantic: "Semantic Search",
  bm25: "BM25 Search",
  rrf: "RRF Fusion",
  reranked: "Reranking",
  final: "Final Selected Chunks",
};
const score = (value: number | null | undefined) =>
  value == null ? "Unavailable" : value.toFixed(6);
export default function RetrievalInspection({
  stages: results,
}: {
  stages: Record<string, RetrievalHit[]>;
}) {
  return (
    <Card>
      <h3>Retrieval inspection</h3>
      <p className="muted text-sm">
        Raw scores use different scales. Original rank is the candidate rank
        before reranking; final rank is after reranking and selection.
      </p>
      <Tabs defaultValue="semantic">
        <TabsList>
          {Object.entries(stages).map(([key, label]) => (
            <TabsTrigger key={key} value={key}>
              {label}
            </TabsTrigger>
          ))}
        </TabsList>
        {Object.entries(stages).map(([key, label]) => (
          <TabsContent key={key} value={key}>
            {!results[key]?.length ? (
              <p>No results or stage not executed.</p>
            ) : (
              <div style={{ overflowX: "auto" }}>
                <table aria-label={label}>
                  <thead>
                    <tr>
                      {[
                        "Chunk ID",
                        "Filename",
                        "Page",
                        "Original Rank",
                        "Cosine Similarity",
                        "BM25 Score",
                        "RRF Score",
                        "Reranker Score",
                        "Final Rank",
                        "Rank Change",
                      ].map((h) => (
                        <th key={h}>{h}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {results[key].map((hit) => (
                      <tr key={hit.chunk_id}>
                        <td>
                          <details>
                            <summary>{hit.chunk_id}</summary>
                            <pre>{hit.payload.text}</pre>
                          </details>
                        </td>
                        <td>{hit.payload.filename}</td>
                        <td>{hit.payload.page_number ?? "Unavailable"}</td>
                        <td>
                          {hit.original_rank ??
                            hit.semantic_rank ??
                            hit.bm25_rank ??
                            hit.rank}
                        </td>
                        <td>{score(hit.similarity)}</td>
                        <td>{score(hit.bm25_score)}</td>
                        <td>{score(hit.rrf_score)}</td>
                        <td>{score(hit.reranker_score)}</td>
                        <td>
                          {hit.final_rank ?? hit.reranker_rank ?? "Unavailable"}
                        </td>
                        <td>
                          {hit.original_rank != null &&
                          (hit.final_rank ?? hit.reranker_rank) != null
                            ? `${hit.original_rank} → ${hit.final_rank ?? hit.reranker_rank}`
                            : "Unavailable"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </TabsContent>
        ))}
      </Tabs>
    </Card>
  );
}
