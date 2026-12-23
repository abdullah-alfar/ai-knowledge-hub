import { afterEach, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ToolCall } from "./ToolCall";
import type { ToolCall as ToolCallRecord } from "../types";

afterEach(cleanup);

const base: ToolCallRecord = {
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
  latency_ms: { selection: 1880.4, execution: 3.1, answering: 2400 },
};

it("shows tool name, arguments, result and latencies when expanded", async () => {
  render(<ToolCall tool={base} />);
  const summary = screen.getByText(/Tool: count_documents/);
  await userEvent.click(summary);
  expect(screen.getByText("status: failed")).toBeTruthy();
  expect(screen.getByText("2 documents")).toBeTruthy();
  expect(screen.getByText("Model, verified")).toBeTruthy();
  expect(screen.getByText("Selection")).toBeTruthy();
  expect(screen.getByText("Execution")).toBeTruthy();
  expect(screen.getByText("Answering")).toBeTruthy();
});

it("shows a list result with template fallback", () => {
  render(
    <ToolCall
      tool={{
        ...base,
        tool: "list_documents",
        arguments: { status: null, limit: 5 },
        result: {
          documents: [
            {
              filename: "a.pdf",
              status: "indexed",
              created_at: "2026-12-01T00:00:00Z",
            },
          ],
          status: null,
          limit: 5,
        },
        answer_source: "template",
        fallback_reason: "filenames_missing:1",
      }}
    />,
  );
  expect(screen.getByText("a.pdf (indexed)")).toBeTruthy();
  expect(screen.getByText("status: any, limit: 5")).toBeTruthy();
  expect(screen.getByText("Template (filenames missing:1)")).toBeTruthy();
});

it("explains a rejected selection without executing anything", () => {
  render(
    <ToolCall
      tool={{
        ...base,
        status: "rejected",
        tool: null,
        arguments: null,
        result: null,
        proposed_tool: "delete_documents",
        rejection_reason: "unknown_tool",
        answer_source: null,
        fallback_tool: "search_documents",
        latency_ms: { selection: 900, execution: 4000, answering: null },
      }}
    />,
  );
  expect(screen.getByText(/rejected, searched documents/)).toBeTruthy();
  expect(
    screen.getByText("The model proposed a tool that is not allowed"),
  ).toBeTruthy();
  expect(screen.getByText("delete_documents")).toBeTruthy();
  expect(screen.getByText("Not executed")).toBeTruthy();
});

it("renders nothing for messages saved before tool calling", () => {
  const { container } = render(
    <>
      <ToolCall tool={null} />
      <ToolCall tool={undefined} />
    </>,
  );
  expect(container.innerHTML).toBe("");
});
