import { test, expect } from "@playwright/test";

// Mocked Laravel transport: checks that chat opts into tool routing and renders the
// Tool section for new answers while old answers (no tool) still render.
test("chat sends tool routing and shows an expandable Tool section", async ({
  page,
}) => {
  const messages: unknown[] = [
    {
      id: 1,
      role: "assistant",
      content: "Saved before tool calling.",
      status: "answered",
      model: "qwen2.5:3b",
      metrics: null,
      sources: [],
      created_at: "2026-12-01T10:00:00Z",
    },
  ];
  let askBody: Record<string, unknown> | null = null;
  await page.addInitScript(() =>
    sessionStorage.setItem("hub.token", "test-session"),
  );
  await page.route("**/api/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path === "/api/me")
      return route.fulfill({
        json: { user: { id: 1, name: "Test", email: "test@example.test" } },
      });
    if (path === "/api/conversations")
      return route.fulfill({
        json: { data: [{ id: 7, title: "Tools" }], last_page: 1 },
      });
    if (path === "/api/conversations/7/messages")
      return route.fulfill({
        json: { data: messages, meta: { last_page: 1 } },
      });
    if (path === "/api/conversations/7/ask") {
      askBody = request.postDataJSON();
      const answer = {
        id: 3,
        role: "assistant",
        content: "You have 2 failed documents.",
        status: "answered",
        model: "qwen2.5:3b",
        metrics: null,
        sources: [],
        created_at: "2026-12-23T10:00:00Z",
        tool: {
          version: "document-tools@1.0.0",
          status: "executed",
          tool: "count_documents",
          arguments: { status: "failed" },
          proposed_tool: null,
          rejection_reason: null,
          result: { count: 2, status: "failed" },
          answer_source: "llm",
          fallback_reason: null,
          fallback_tool: null,
          latency_ms: { selection: 1880, execution: 3, answering: 2400 },
        },
      };
      messages.push(
        {
          id: 2,
          role: "user",
          content: "How many failed documents do I have?",
          status: "completed",
          model: null,
          metrics: null,
          sources: [],
          created_at: "2026-12-23T10:00:00Z",
        },
        answer,
      );
      return route.fulfill({ json: { data: answer } });
    }
    return route.fulfill({ json: { data: [], meta: { last_page: 1 } } });
  });

  await page.goto("/chat/7");
  await expect(page.getByText("Saved before tool calling.")).toBeVisible();
  await expect(page.getByText(/Tool:/)).toHaveCount(0);

  await page
    .getByLabel("Your question")
    .fill("How many failed documents do I have?");
  await page.getByRole("button", { name: "Send question" }).click();
  await expect(page.getByText("You have 2 failed documents.")).toBeVisible();
  expect(askBody).toMatchObject({
    question: "How many failed documents do I have?",
    tool_routing: true,
  });
  expect(askBody).not.toHaveProperty("user_id");

  const summary = page.getByText("Tool: count_documents");
  await expect(summary).toBeVisible();
  await expect(page.getByText("status: failed")).toBeHidden();
  await summary.click();
  await expect(page.getByText("status: failed")).toBeVisible();
  await expect(page.getByText("2 documents", { exact: true })).toBeVisible();
  await expect(page.getByText("Model, verified")).toBeVisible();
});
