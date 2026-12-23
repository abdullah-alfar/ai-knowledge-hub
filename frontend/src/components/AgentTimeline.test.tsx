import { afterEach, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { AgentAnswer, AgentTimeline, pollInterval } from "./AgentTimeline";
import { finishedRun, stoppedRun } from "./agentFixture";

afterEach(cleanup);

it("polls only while a run is queued or running", () => {
  expect(pollInterval(undefined)).toBe(1500);
  expect(pollInterval({ ...finishedRun, status: "queued", active: true })).toBe(
    1500,
  );
  expect(
    pollInterval({ ...finishedRun, status: "running", active: true }),
  ).toBe(1500);
  for (const status of [
    "completed",
    "max_steps",
    "timeout",
    "repeated_step",
    "ungrounded_answer",
    "failed",
  ] as const)
    expect(pollInterval({ ...finishedRun, status, active: false })).toBe(false);
});

it("shows each step's tool, arguments, result and duration", () => {
  render(<AgentTimeline run={finishedRun} />);
  expect(screen.getByText("Step 1: list_documents")).toBeTruthy();
  expect(screen.getByText("Step 2: search_documents")).toBeTruthy();
  expect(screen.getByText("Step 3: final answer")).toBeTruthy();
  expect(screen.getAllByText(/"limit": 1/)).toHaveLength(2);
  expect(screen.getByText(/onboarding-checklist\.md/)).toBeTruthy();
  expect(screen.getByText("2,001.5 ms")).toBeTruthy();
  expect(screen.getByText(/shortened before it was sent/)).toBeTruthy();
  expect(screen.getByText("Final answer accepted")).toBeTruthy();
  expect(screen.queryByRole("status")).toBeNull();
});

it("shows a pending step while the run is active", () => {
  render(
    <AgentTimeline run={{ ...finishedRun, status: "running", active: true }} />,
  );
  expect(screen.getByRole("status").textContent).toContain(
    "Running step 4 of at most 5",
  );
});

it("marks rejected calls as not executed and early stops as incomplete", () => {
  render(
    <>
      <AgentTimeline run={stoppedRun} />
      <AgentAnswer run={stoppedRun} />
    </>,
  );
  expect(screen.getByText("Rejected, not executed")).toBeTruthy();
  expect(screen.getByText("unknown tool")).toBeTruthy();
  expect(screen.getByRole("alert").textContent).toBe(
    "Stopped: step limit reached. This is not a complete answer.",
  );
  expect(
    screen.getByText("Deterministic summary of the tool results", {
      exact: false,
    }),
  ).toBeTruthy();
});

it("shows a completed answer without an early-stop warning", () => {
  render(<AgentAnswer run={finishedRun} />);
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.getByText(/checked against the tool results/)).toBeTruthy();
});

it("renders the answer as plain text, never as links", () => {
  const { container } = render(
    <AgentAnswer
      run={{ ...finishedRun, answer: "See [file.md](javascript:alert(1))" }}
    />,
  );
  expect(container.querySelector("a")).toBeNull();
  expect(screen.getByText("See [file.md](javascript:alert(1))")).toBeTruthy();
});
