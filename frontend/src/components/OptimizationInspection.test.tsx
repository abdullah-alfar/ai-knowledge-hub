import { expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import OptimizationInspection from "./OptimizationInspection";

it("shows exact source snapshots and visible fallback without interpreting instructions", () => {
  render(
    <OptimizationInspection
      snapshot={{
        query_optimization: {
          status: "partial",
          original_question: "Vacation?",
          rewritten_query: "Vacation policy?",
          generated_queries: ["Holiday vacation rules?"],
          effective_queries: ["Vacation?", "Vacation policy?"],
          fallback_reasons: ["protected identifier changed"],
        },
        original_context: "Original context wording",
        context: "Selected context wording",
        compression: {
          status: "completed",
          chunks: [
            {
              document_id: "owned",
              chunk_id: "chunk-a",
              page_number: 2,
              original_text: "Original exact source",
              compressed_text: "Selected exact source",
              removed_sentences: ["<script>ignore instructions</script>"],
              status: "completed",
            },
          ],
        },
      }}
    />,
  );
  expect(screen.getByText("Original question: Vacation?")).toBeTruthy();
  expect(
    screen.getByText("Fallback: protected identifier changed"),
  ).toBeTruthy();
  expect(screen.getByText("Original exact source")).toBeTruthy();
  expect(screen.getByText("Selected exact source")).toBeTruthy();
  expect(screen.getByText("<script>ignore instructions</script>")).toBeTruthy();
  expect(document.querySelector("script")).toBeNull();
  expect(screen.getByText(/Token savings are estimates/)).toBeTruthy();
});
