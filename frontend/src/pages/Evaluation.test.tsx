import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import Evaluation from "./Evaluation";
import { evaluationRun } from "../evaluationFixture";

beforeEach(() => {
  // Recharts needs a ResizeObserver in jsdom.
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      const body = url.endsWith("/evaluation/runs")
        ? {
            runs: [
              {
                run_id: evaluationRun.run_id,
                status: "completed",
                case_results: 3,
                judge_available: false,
              },
            ],
          }
        : evaluationRun;
      return new Response(JSON.stringify(body), { status: 200 });
    }),
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function renderPage() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <Evaluation />
    </QueryClientProvider>,
  );
}

it("shows settings, comparison with coverage and never names a winner", async () => {
  renderPage();
  const table = await screen.findByRole("table", {
    name: "Configuration comparison",
  });
  expect(screen.getByText("0 of 30 cases reviewed")).toBeTruthy();
  expect(screen.getByText(/string-based matching/)).toBeTruthy();
  const bm25 = within(table).getByText("BM25").closest("tr")!;
  const cells = within(bm25).getAllByRole("cell");
  expect(cells[1].textContent).toBe("50.0% n=2"); // answer correctness
  // Null precision renders n/a with its coverage, not 0%.
  expect(cells[3].textContent).toBe("n/a n=0");
  expect(within(table).queryByText("Hybrid + all optimizations")).toBeNull();
  expect(document.body.textContent).not.toMatch(/winner|best config/i);
});

it("filters failures by stage and opens a case with chunks, context and timings", async () => {
  renderPage();
  const failed = await screen.findByRole("table", { name: "Failed cases" });
  expect(within(failed).getAllByRole("row")).toHaveLength(3);
  await userEvent.selectOptions(
    screen.getByLabelText("Failure stage"),
    "retrieval",
  );
  expect(
    within(screen.getByRole("table", { name: "Failed cases" })).getAllByRole(
      "row",
    ),
  ).toHaveLength(2);
  await userEvent.click(
    screen.getByRole("button", { name: "Open bm25 paraphrase-001" }),
  );
  const detail = screen.getByRole("region", { name: "Case detail" });
  expect(within(detail).getByText("Question paraphrase-001")).toBeTruthy();
  expect(
    within(detail).getByRole("table", { name: "Retrieved chunks" }),
  ).toBeTruthy();
  expect(within(detail).getByText(/\[1\] hr-sick-leave/)).toBeTruthy();
  expect(within(detail).getByText("5.95 s")).toBeTruthy();
  await userEvent.selectOptions(
    screen.getByLabelText("Failure stage"),
    "context",
  );
  expect(screen.getByText("No failed cases for this filter")).toBeTruthy();
});
