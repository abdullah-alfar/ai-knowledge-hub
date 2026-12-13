import { test, expect } from "@playwright/test";

test("optimization controls validate and forward seven options", async ({
  page,
}) => {
  // Mocked transport regression; these scores are fixtures, not model verification.
  await page.addInitScript(() =>
    sessionStorage.setItem("hub.token", "test-session"),
  );
  let sent: Record<string, unknown> | undefined;
  const hit = {
    chunk_id: "chunk-a",
    rank: 1,
    original_rank: 2,
    final_rank: 1,
    similarity: null,
    bm25_score: 2.3,
    rrf_score: 0.03,
    reranker_score: -1.2,
    payload: {
      document_id: "owned",
      text: "Fixture policy text",
      filename: "policy.txt",
    },
  };
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/me")
      return route.fulfill({
        json: { user: { id: 1, name: "Test", email: "test@example.test" } },
      });
    if (path === "/api/settings")
      return route.fulfill({ json: { top_k: 5, min_similarity: 0.7 } });
    if (path === "/api/conversations")
      return route.fulfill({ json: { data: { id: 1 } } });
    if (path.endsWith("/preview")) {
      sent = route.request().postDataJSON();
      return route.fulfill({
        json: {
          sources: [],
          retrieved_chunks: [hit],
          messages: [{ role: "system", content: "Fixture prompt" }],
          token_budget: { estimated: true },
          metrics: { bm25_ms: 1.25, reranker_load_ms: null },
          retrieval_stages: { bm25: [hit], reranked: [hit], final: [hit] },
        },
      });
    }
    return route.fulfill({ json: { data: [], meta: { last_page: 1 } } });
  });
  await page.goto("/playground");
  await page
    .getByLabel("Question", { exact: true })
    .fill("NDMO-DQ-007 employee_records");
  await page.getByLabel("Retrieval strategy").selectOption("hybrid");
  await page.getByLabel("Enable Query Rewriting", { exact: true }).check();
  await page
    .getByLabel("Enable Multi-Query Retrieval", { exact: true })
    .check();
  await page.getByLabel("Enable Context Compression", { exact: true }).check();
  await page.getByLabel("Number of Queries", { exact: true }).fill("3");
  await page
    .getByLabel("Compression Minimum Similarity", { exact: true })
    .fill("0.4");
  await page
    .getByLabel("Compression Target Ratio", { exact: true })
    .fill("0.5");
  await page
    .getByLabel("Minimum Selected Sentences", { exact: true })
    .fill("1");
  await page.getByLabel("Candidate Top K", { exact: true }).fill("1");
  await page.getByRole("button", { name: "Preview RAG Prompt" }).click();
  await expect(
    page.getByText("Candidate Top K: Must be at least Final Top K"),
  ).toBeVisible();
  expect(sent).toBeUndefined();
  await page.getByLabel("Candidate Top K", { exact: true }).fill("20");
  await page.getByRole("button", { name: "Preview RAG Prompt" }).click();
  await expect(
    page.getByRole("heading", { name: "Retrieval inspection" }),
  ).toBeVisible();
  expect(sent).toMatchObject({
    retrieval_strategy: "hybrid",
    candidate_top_k: 20,
    final_top_k: 5,
    bm25_k1: 1.5,
    bm25_b: 0.75,
    rrf_k: 60,
    query_rewriting_enabled: true,
    multi_query_enabled: true,
    context_compression_enabled: true,
    query_count: 3,
    compression_min_similarity: 0.4,
    compression_target_ratio: 0.5,
    compression_min_sentences: 1,
  });
  await page.getByRole("tab", { name: "Final Selected Chunks" }).click();
  await expect(page.getByRole("table")).toContainText("2 → 1");
  await expect(page.getByRole("table")).toContainText("-1.200000");
  await page.getByRole("tab", { name: "Raw JSON Response" }).click();
  await expect(
    page.getByRole("tabpanel").filter({ hasText: '"retrieval_stages"' }),
  ).toBeVisible();
});
