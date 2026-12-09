import { expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import RetrievalInspection from "./RetrievalInspection";

it("shows raw reranking scores and rank changes without inventing cosine", async () => {
  render(
    <RetrievalInspection
      stages={{
        final: [
          {
            chunk_id: "chunk-a",
            rank: 1,
            original_rank: 3,
            final_rank: 1,
            similarity: null,
            bm25_score: 2.3,
            rrf_score: 0.03,
            reranker_score: -1.2,
            payload: { text: "Policy text", filename: "policy.txt" },
          },
        ],
      }}
    />,
  );
  await userEvent.click(
    screen.getByRole("tab", { name: "Final Selected Chunks" }),
  );
  expect(screen.getByRole("table")).toBeTruthy();
  expect(screen.getByText("3 → 1")).toBeTruthy();
  expect(screen.getByText("-1.200000")).toBeTruthy();
  expect(screen.getByText("2.300000")).toBeTruthy();
  expect(screen.getAllByText("Unavailable").length).toBeGreaterThan(0);
  await userEvent.click(screen.getByText("chunk-a"));
  expect(screen.getByText("Policy text")).toBeTruthy();
});
