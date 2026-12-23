import { test, expect } from "@playwright/test";
import { evaluationRun } from "../src/evaluationFixture";

test("evaluation page compares configurations and drills into a failed case", async ({
  page,
}) => {
  // Mocked Laravel transport; the fixture numbers are not benchmark results.
  await page.addInitScript(() =>
    sessionStorage.setItem("hub.token", "test-session"),
  );
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/me")
      return route.fulfill({
        json: { user: { id: 1, name: "Test", email: "test@example.test" } },
      });
    if (path === "/api/evaluation/runs")
      return route.fulfill({
        json: {
          runs: [
            {
              run_id: evaluationRun.run_id,
              status: "completed",
              case_results: 3,
              judge_available: false,
            },
          ],
        },
      });
    if (path === `/api/evaluation/runs/${evaluationRun.run_id}`)
      return route.fulfill({ json: evaluationRun });
    return route.fulfill({ json: { data: [], meta: { last_page: 1 } } });
  });
  await page.goto("/evaluation");
  await expect(page.getByRole("link", { name: "Evaluation" })).toHaveAttribute(
    "href",
    "/evaluation",
  );
  await expect(page.getByRole("heading", { name: "Evaluation" })).toBeVisible();
  await expect(page.getByLabel("Benchmark run")).toHaveValue(
    evaluationRun.run_id,
  );
  await expect(page.getByText("0 of 30 cases reviewed")).toBeVisible();
  const comparison = page.getByRole("table", {
    name: "Configuration comparison",
  });
  await expect(comparison.getByRole("row")).toHaveCount(3);
  await expect(page.getByLabel("Quality versus latency chart")).toBeVisible();
  await expect(page.locator("body")).not.toContainText(/winner/i);
  await page.getByLabel("Failure stage").selectOption("retrieval");
  await page.getByRole("button", { name: "Open bm25 paraphrase-001" }).click();
  const detail = page.getByRole("region", { name: "Case detail" });
  await expect(detail).toContainText("Question paraphrase-001");
  await expect(
    detail.getByRole("table", { name: "Retrieved chunks" }),
  ).toContainText("hr-sick-leave");
  await expect(
    detail.getByRole("table", { name: "Stage timings" }),
  ).toContainText("5.95 s");
});
