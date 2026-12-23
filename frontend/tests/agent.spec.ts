import { test, expect } from "@playwright/test";

// Mocked Laravel transport: start a run, watch the timeline fill by polling, see the
// early-stop warning, and check that polling stops once the run has ended.
test("agent page starts a run, polls its steps and marks an early stop", async ({
  page,
}) => {
  const step = (
    number: number,
    tool: string,
    args: object,
    result: object,
  ) => ({
    number,
    type: "tool_call",
    status: "succeeded",
    tool,
    arguments: args,
    result,
    truncated: false,
    error: null,
    latency_ms: { model: 2000, execution: 2 },
    created_at: "2026-12-23T10:00:00Z",
  });
  const steps = [
    step(
      1,
      "list_documents",
      { status: "failed", limit: 5 },
      {
        documents: [
          {
            ref: "D1",
            filename: "scanned-contract.pdf",
            status: "failed",
            uploaded_at: "2026-12-23T09:00:00Z",
          },
        ],
        status: "failed",
        limit: 5,
      },
    ),
    {
      ...step(2, "get_document_details", { document_ref: "D9" }, {}),
      status: "rejected",
      result: null,
      error: "unknown_document_ref",
    },
  ];
  const base = {
    id: 9,
    question: "Why did my failed document fail?",
    answer: null,
    answer_source: null,
    error: null,
    model: "qwen2.5:3b",
    latency_ms: null,
    limits: { max_steps: 5, max_seconds: 120 },
    created_at: "2026-12-23T10:00:00Z",
    finished_at: null,
  };
  let polls = 0;
  let body: Record<string, unknown> | null = null;
  let started = false;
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
    if (path === "/api/agent/runs" && request.method() === "POST") {
      body = request.postDataJSON();
      started = true;
      return route.fulfill({
        status: 202,
        json: {
          data: { ...base, status: "queued", active: true, steps: [] },
        },
      });
    }
    if (path === "/api/agent/runs")
      return route.fulfill({
        json: {
          data: started ? [{ ...base, status: "running", active: true }] : [],
          meta: { last_page: 1 },
        },
      });
    if (path === "/api/agent/runs/9") {
      polls++;
      const done = polls >= 3;
      return route.fulfill({
        json: {
          data: {
            ...base,
            status: done ? "timeout" : "running",
            active: !done,
            complete: false,
            stopped_early: done,
            step_count: Math.min(polls, 2),
            answer: done
              ? "The agent stopped early (the time limit (120 seconds) was reached), so this is not a complete answer."
              : null,
            answer_source: done ? "summary" : null,
            steps: steps.slice(0, Math.min(polls, 2)),
          },
        },
      });
    }
    return route.fulfill({ json: { data: [], meta: { last_page: 1 } } });
  });

  await page.goto("/agent");
  await page
    .getByLabel("Agent question")
    .fill("Why did my failed document fail?");
  await page.getByRole("button", { name: "Run agent" }).click();
  await expect(page).toHaveURL(/\/agent\/9$/);
  expect(body).toEqual({ question: "Why did my failed document fail?" });

  await expect(page.getByText("Step 1: list_documents")).toBeVisible();
  await expect(page.getByText("Step 2: get_document_details")).toBeVisible();
  await expect(page.getByText("Rejected, not executed")).toBeVisible();
  await expect(page.getByRole("alert")).toHaveText(
    "Stopped: time limit reached. This is not a complete answer.",
  );
  const afterStop = polls;
  await page.waitForTimeout(3500);
  expect(polls).toBe(afterStop);
});
