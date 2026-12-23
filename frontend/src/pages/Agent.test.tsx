import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import Agent from "./Agent";
import { finishedRun } from "../components/agentFixture";

let runFetches = 0;
beforeEach(() => {
  runFetches = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      if (url === "/api/agent/runs/4") {
        runFetches++;
        const body =
          runFetches < 3
            ? {
                ...finishedRun,
                status: "running",
                active: true,
                complete: false,
                steps: finishedRun.steps!.slice(0, runFetches),
              }
            : finishedRun;
        return new Response(JSON.stringify({ data: body }), { status: 200 });
      }
      return new Response(
        JSON.stringify({ data: [finishedRun], meta: { last_page: 1 } }),
        { status: 200 },
      );
    }),
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it(
  "polls the timeline while running and stops once the run ends",
  { timeout: 15_000 },
  async () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={["/agent/4"]}>
          <Routes>
            <Route path="/agent/:id" element={<Agent />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(await screen.findByText("Step 1: list_documents")).toBeTruthy();
    expect(screen.getByRole("status").textContent).toContain("Running step 2");
    await screen.findByText("Step 3: final answer", {}, { timeout: 6000 });
    expect(screen.getByText(finishedRun.answer!)).toBeTruthy();
    const after = runFetches;
    expect(after).toBe(3);
    await new Promise((r) => setTimeout(r, 3200));
    await waitFor(() => expect(runFetches).toBe(after));
  },
);
