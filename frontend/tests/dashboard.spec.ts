import { test, expect } from "@playwright/test";
import { writeFileSync, mkdirSync } from "node:fs";
test("native stack: auth, indexing, chat, sources, preview, analytics and deletion", async ({
  page,
  browser,
}) => {
  const stamp = Date.now();
  const email = `dashboard.qa.${stamp}@example.test`;
  const password = "LearningDashboard!2026";
  const evidence: Record<string, unknown> = { email };
  const calls: string[] = [];
  page.on("request", (r) => {
    if (r.url().includes("/api/")) calls.push(r.url());
  });
  await page.goto("/documents");
  await expect(page).toHaveURL(/login/);
  await page.getByRole("link", { name: "Create an account" }).click();
  await page.getByLabel("Full name").fill("Dashboard QA");
  await page.getByLabel("Email address").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByLabel("Confirm password").fill(password);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(
    page.getByRole("heading", { name: "Welcome back, Dashboard." }),
  ).toBeVisible();
  const token = await page.evaluate(() => sessionStorage.getItem("hub.token"));
  const headers = { Authorization: `Bearer ${token}` };
  const settings = await page.request.get("/api/settings", { headers });
  evidence.settings = await settings.json();
  expect(settings.ok()).toBeTruthy();
  await page.getByRole("link", { name: "Documents", exact: true }).click();
  const filename = `dashboard-policy-${stamp}.txt`;
  const text =
    "Fictional Cedar HR policy. All full-time employees receive 24 paid vacation days each calendar year. Vacation requests must be submitted to HR at least 10 working days before the planned leave. IT support can reset passwords through the internal help desk. Database administrators perform encrypted MariaDB backups every night.";
  const uploaded = page.waitForResponse(
    (r) =>
      r.url().endsWith("/api/documents") && r.request().method() === "POST",
  );
  await page.getByLabel("Upload documents").setInputFiles({
    name: filename,
    mimeType: "text/plain",
    buffer: Buffer.from(text),
  });
  const upload = await (await uploaded).json();
  const doc = upload.data;
  evidence.document_id = doc.id;
  await expect(
    page
      .getByRole("row")
      .filter({ hasText: filename })
      .getByText("indexed", { exact: true }),
  ).toBeVisible({ timeout: 120_000 });
  const document = await (
    await page.request.get(`/api/documents/${doc.id}`, { headers })
  ).json();
  evidence.document = document;
  await page.locator(".document-name").filter({ hasText: filename }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.keyboard.press("Escape");
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: `Download ${filename}` }).click();
  expect((await download).suggestedFilename()).toBe(filename);
  await page.getByRole("link", { name: /AI Chat/ }).click();
  await page
    .getByLabel("Your question")
    .fill(
      "How many paid vacation days do full-time employees receive each year?",
    );
  const asking = page.waitForResponse((r) => r.url().endsWith("/ask"));
  await page.getByRole("button", { name: "Send question" }).click();
  const answer = await (await asking).json();
  evidence.answer = answer;
  expect(answer.data.status).toBe("answered");
  await expect(page.locator(".message-assistant")).toContainText("24");
  await page.locator(".source-button").first().click();
  await expect(page.getByRole("dialog")).toContainText(filename);
  await expect(page.getByRole("dialog")).toContainText("24 paid vacation days");
  await page.keyboard.press("Escape");
  const conversationURL = page.url();
  await page.reload();
  await expect(page.locator(".message-assistant")).toContainText("24");
  evidence.conversation_url = conversationURL;
  const other = await browser.newContext();
  const otherPage = await other.newPage();
  await otherPage.goto("/register");
  await otherPage.getByLabel("Full name").fill("Other QA");
  await otherPage.getByLabel("Email address").fill(`other.${email}`);
  await otherPage.getByLabel("Password", { exact: true }).fill(password);
  await otherPage.getByLabel("Confirm password").fill(password);
  await otherPage.getByRole("button", { name: "Create account" }).click();
  await expect(
    otherPage.getByRole("heading", { name: "Welcome back, Other." }),
  ).toBeVisible();
  await otherPage.getByRole("link", { name: "Documents", exact: true }).click();
  await expect(otherPage.getByText(filename)).toHaveCount(0);
  const otherToken = await otherPage.evaluate(() =>
    sessionStorage.getItem("hub.token"),
  );
  const forbidden = await otherPage.request.get(`/api/documents/${doc.id}`, {
    headers: { Authorization: `Bearer ${otherToken}` },
  });
  expect([403, 404]).toContain(forbidden.status());
  evidence.cross_user_status = forbidden.status();
  await other.close();
  await page.getByRole("link", { name: "RAG Playground", exact: true }).click();
  await page
    .getByLabel("Question", { exact: true })
    .fill("How many paid vacation days are provided?");
  const previewing = page.waitForResponse((r) => r.url().endsWith("/preview"));
  await page.getByRole("button", { name: "Preview RAG Prompt" }).click();
  const previewResponse = await previewing;
  expect(previewResponse.ok()).toBeTruthy();
  evidence.preview = await previewResponse.json();
  expect(
    (
      evidence.preview as {
        metrics: { generation: unknown; input_tokens: unknown };
      }
    ).metrics.generation,
  ).toBeNull();
  expect(
    (evidence.preview as { metrics: { input_tokens: unknown } }).metrics
      .input_tokens,
  ).toBeNull();
  await page.getByRole("tab", { name: "System Prompt", exact: true }).click();
  await expect(
    page.getByRole("tabpanel", { name: "System Prompt", exact: true }),
  ).not.toContainText("Inspect before you generate");
  await page.getByRole("tab", { name: "Token Budget", exact: true }).click();
  await expect(
    page.getByRole("tabpanel", { name: "Token Budget", exact: true }),
  ).toContainText("estimated");
  const convs = await (
    await page.request.get("/api/conversations", { headers })
  ).json();
  const playground = convs.data.find(
    (c: { title: string }) => c.title === "RAG Playground",
  );
  const previewMessages = await (
    await page.request.get(`/api/conversations/${playground.id}/messages`, {
      headers,
    })
  ).json();
  expect(previewMessages.data).toHaveLength(0);
  evidence.preview_saved_messages = 0;
  await page.getByRole("link", { name: "AI Analytics", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "AI Analytics", exact: true }),
  ).toBeVisible();
  evidence.analytics = await (
    await page.request.get("/api/dashboard", { headers })
  ).json();
  expect((evidence.analytics as { questions: number }).questions).toBe(1);
  await page.getByRole("link", { name: "Overview", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Welcome back, Dashboard." }),
  ).toBeVisible();
  await page.screenshot({
    path: "test-results/overview-light.png",
    fullPage: true,
  });
  await page.getByRole("button", { name: "Toggle theme" }).click();
  await page.screenshot({
    path: "test-results/overview-dark.png",
    fullPage: true,
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({
    path: "test-results/overview-mobile.png",
    fullPage: true,
  });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.getByRole("link", { name: "Documents", exact: true }).click();
  await page.getByRole("button", { name: `Delete ${filename}` }).click();
  await page.getByRole("button", { name: "Confirm deletion" }).click();
  await expect(page.getByRole("row").filter({ hasText: filename })).toHaveCount(
    0,
    { timeout: 120_000 },
  );
  evidence.deleted = true;
  await page.getByRole("button", { name: /Dashboard QA/ }).click();
  await page.getByRole("menuitem", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/login/);
  await page.getByLabel("Email address").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(
    page.getByRole("heading", { name: "Welcome back, Dashboard." }),
  ).toBeVisible();
  await page.evaluate(() => {
    sessionStorage.setItem("hub.token", "expired-token");
  });
  await page.reload();
  await expect(page).toHaveURL(/login/);
  evidence.browser_api_hosts = [...new Set(calls.map((u) => new URL(u).host))];
  mkdirSync("test-results", { recursive: true });
  writeFileSync(
    "test-results/native-evidence.json",
    JSON.stringify(evidence, null, 2),
  );
});
