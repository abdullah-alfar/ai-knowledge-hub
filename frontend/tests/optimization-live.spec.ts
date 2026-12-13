import { test, expect } from "@playwright/test";
import { mkdirSync, writeFileSync } from "node:fs";

test("native optimization: preview, owned retrieval, persisted answer and source snapshot", async ({
  page,
}) => {
  test.skip(
    process.env.RUN_OPTIMIZATION_INTEGRATION !== "1",
    "Requires native Laravel, MariaDB, Qdrant and Ollama",
  );
  const stamp = Date.now();
  await page.goto("/register");
  await page.getByLabel("Full name").fill("Optimization QA");
  await page
    .getByLabel("Email address")
    .fill(`optimization.${stamp}@example.test`);
  await page
    .getByLabel("Password", { exact: true })
    .fill("LearningDashboard!2026");
  await page.getByLabel("Confirm password").fill("LearningDashboard!2026");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(
    page.getByRole("heading", { name: "Welcome back, Optimization." }),
  ).toBeVisible();
  const token = await page.evaluate(() => sessionStorage.getItem("hub.token"));
  const headers = { Authorization: `Bearer ${token}` };
  const filename = `optimization-policy-${stamp}.txt`;
  const original =
    "Fictional learning policy. Employees receive 24 paid vacation days annually. Vacation requests must reach managers 10 working days before leave. The staff portal accepts vacation requests.";
  const upload = await page.request.post("/api/documents", {
    headers,
    multipart: {
      file: {
        name: filename,
        mimeType: "text/plain",
        buffer: Buffer.from(original),
      },
    },
  });
  expect(upload.ok()).toBeTruthy();
  const document = (await upload.json()).data;
  await expect
    .poll(
      async () => {
        const response = await page.request.get(
          `/api/documents/${document.id}`,
          { headers },
        );
        return (await response.json()).data.status;
      },
      { timeout: 120_000 },
    )
    .toBe("indexed");
  await page.goto("/playground");
  const question = "How many paid vacation days are available?";
  await page.getByLabel("Question", { exact: true }).fill(question);
  await page.getByLabel("Retrieval strategy").selectOption("hybrid");
  await page.getByLabel("Minimum semantic similarity").fill("-1");
  for (const label of [
    "Enable Query Rewriting",
    "Enable Multi-Query Retrieval",
    "Enable Context Compression",
  ]) {
    await page.getByLabel(label, { exact: true }).check();
  }
  const previewing = page.waitForResponse((r) => r.url().endsWith("/preview"));
  await page.getByRole("button", { name: "Preview RAG Prompt" }).click();
  const previewResponse = await previewing;
  expect(previewResponse.ok()).toBeTruthy();
  const preview = await previewResponse.json();
  expect(preview.metrics.optimization_llm_calls).toBe(1);
  expect(preview.metrics.answer_llm_calls).toBe(0);
  expect(preview.query_optimization.effective_queries).toContain(question);
  expect(preview.messages[1].content).toContain(question);
  for (const query of preview.per_query_retrieval) {
    for (const hit of query.results)
      expect(hit.payload.document_id).toBe(document.id);
  }
  await expect(
    page.getByRole("heading", {
      name: "Query optimization and context compression",
      exact: true,
    }),
  ).toBeVisible();
  const generating = page.waitForResponse((r) => r.url().endsWith("/ask"));
  await page.getByRole("button", { name: "Generate Answer" }).click();
  const answerResponse = await generating;
  expect(answerResponse.ok()).toBeTruthy();
  const answer = (await answerResponse.json()).data;
  expect(answer.status).toBe("answered");
  expect(answer.content).toContain("24");
  expect(answer.metrics.optimization_llm_calls).toBe(1);
  expect(answer.metrics.answer_llm_calls).toBe(1);
  expect(answer.sources[0].source_text).toBe(original);
  const conversations = (
    await (await page.request.get("/api/conversations", { headers })).json()
  ).data;
  const conversation = conversations.find(
    (c: { title: string }) => c.title === "RAG Playground",
  );
  const stored = (
    await (
      await page.request.get(`/api/conversations/${conversation.id}/messages`, {
        headers,
      })
    ).json()
  ).data;
  const persisted = stored.find(
    (m: { role: string }) => m.role === "assistant",
  );
  expect(persisted.metrics.optimization).toEqual(answer.metrics.optimization);
  expect(persisted.metrics.inspection).toEqual(answer.metrics.inspection);
  expect(persisted.sources[0].source_text).toBe(original);
  mkdirSync("test-results", { recursive: true });
  writeFileSync(
    "test-results/optimization-native.json",
    JSON.stringify(
      { document_id: document.id, preview, answer, persisted },
      null,
      2,
    ),
  );
  await page.screenshot({
    path: "test-results/optimization-native.png",
    fullPage: true,
  });
  // Keep only this newly created QA document/message as reproducible historical evidence.
});
