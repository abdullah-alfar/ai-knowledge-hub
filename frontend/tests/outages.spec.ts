import { test, expect } from "@playwright/test";
import { writeFileSync, mkdirSync } from "node:fs";
test("real connection failures are visible without leaking infrastructure", async ({
  page,
}) => {
  test.skip(
    !process.env.DASHBOARD_FAILURE,
    "Requires a separately configured outage QA server.",
  );
  await page.goto("/login");
  await page.getByLabel("Email address").fill(process.env.QA_EMAIL!);
  await page
    .getByLabel("Password", { exact: true })
    .fill("LearningDashboard!2026");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(
    page.getByRole("heading", { name: "Welcome back, Dashboard." }),
  ).toBeVisible();
  await page.getByRole("link", { name: /AI Chat/ }).click();
  await page
    .getByLabel("Your question")
    .fill("How many vacation days are provided?");
  const response = page.waitForResponse((r) => r.url().endsWith("/ask"));
  await page.getByRole("button", { name: "Send question" }).click();
  const failed = await response;
  expect(failed.status()).toBe(200); // Existing API persists a failed assistant message.
  const body = await failed.json();
  expect(body.data.status).toBe("failed");
  await expect(
    page.getByText(body.data.content, { exact: true }).first(),
  ).toBeVisible();
  expect(JSON.stringify(body)).not.toMatch(
    /127\.0\.0\.1|Bearer|api_key|Traceback/,
  );
  await page.getByRole("link", { name: "Settings", exact: true }).click();
  if (process.env.DASHBOARD_FAILURE === "python")
    await expect(page.getByRole("alert")).toBeVisible();
  else
    await expect(
      page.locator(".service").filter({ hasText: "ollama" }),
    ).toContainText("Unavailable");
  mkdirSync("test-results", { recursive: true });
  writeFileSync(
    `test-results/outage-${process.env.DASHBOARD_FAILURE}.json`,
    JSON.stringify({ status: failed.status(), body }, null, 2),
  );
});
