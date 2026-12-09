import { test, expect } from "@playwright/test";

test("a stalled session check shows Retry and recovers without signing out", async ({
  page,
}) => {
  // Controlled network regression: no AI model calls or application data changes.
  await page.addInitScript(() =>
    sessionStorage.setItem("hub.token", "test-session"),
  );
  let recover = false;
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/me") {
      if (!recover) return; // Pending until the frontend deadline.
      await route.fulfill({
        json: { user: { id: 1, name: "Test", email: "test@example.test" } },
      });
      return;
    }
    await route.fulfill({ json: { data: [], meta: { last_page: 1 } } });
  });
  await page.goto("/conversations");
  await expect(page.getByRole("alert")).toContainText("too long to respond", {
    timeout: 20_000,
  });
  expect(await page.evaluate(() => sessionStorage.getItem("hub.token"))).toBe(
    "test-session",
  );
  recover = true;
  await page.getByRole("button", { name: "Retry", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Conversations", exact: true }),
  ).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("an offline session check shows an error instead of a paused loader", async ({
  page,
}) => {
  await page.addInitScript(() => {
    sessionStorage.setItem("hub.token", "test-session");
    Object.defineProperty(navigator, "onLine", { get: () => false });
  });
  await page.route("**/api/me", (route) => route.abort("internetdisconnected"));
  await page.goto("/conversations");
  await expect(page.getByRole("alert")).toContainText("Cannot reach Laravel");
  await expect(
    page.getByRole("button", { name: "Retry", exact: true }),
  ).toBeVisible();
});
