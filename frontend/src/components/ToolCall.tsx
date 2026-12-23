import { Wrench } from "lucide-react";
import type { ToolCall as ToolCallRecord } from "../types";
import { display } from "../api";

const REASONS: Record<string, string> = {
  no_tool_selected: "The model selected no tool",
  multiple_tool_calls: "The model selected more than one tool",
  unknown_tool: "The model proposed a tool that is not allowed",
  invalid_arguments: "The model proposed invalid arguments",
  invalid_selection: "The selection was invalid",
  selection_failed: "Tool selection failed",
  selection_unavailable: "Tool selection was unavailable",
};

function argumentsText(args: ToolCallRecord["arguments"]) {
  const entries = Object.entries(args ?? {});
  if (!entries.length) return "None";
  return entries.map(([k, v]) => `${k}: ${v === null ? "any" : v}`).join(", ");
}

function resultText(tool: ToolCallRecord) {
  const result = tool.result;
  if (!result)
    return tool.answer_source === "rag"
      ? "Cited answer from document search"
      : "Not executed";
  if ("count" in result)
    return `${result.count} document${result.count === 1 ? "" : "s"}`;
  if (!result.documents.length) return "No documents";
  return result.documents.map((d) => `${d.filename} (${d.status})`).join(", ");
}

/** Expandable details of the tool behind an answer. Messages saved before Phase 4.8 have none. */
export function ToolCall({
  tool,
}: {
  tool: ToolCallRecord | null | undefined;
}) {
  if (!tool) return null;
  const rejected = tool.status === "rejected";
  const latency = tool.latency_ms ?? {
    selection: null,
    execution: null,
    answering: null,
  };
  const answer =
    tool.answer_source === "template"
      ? `Template${tool.fallback_reason ? ` (${tool.fallback_reason.replaceAll("_", " ")})` : ""}`
      : tool.answer_source === "llm"
        ? "Model, verified"
        : tool.answer_source === "rag"
          ? "Document search"
          : "Document search (fallback)";
  const rows: [string, string][] = [
    ["Tool", tool.tool ?? "None"],
    ["Status", rejected ? "Rejected" : "Executed"],
    ...(rejected
      ? ([
          [
            "Reason",
            REASONS[tool.rejection_reason ?? ""] ??
              tool.rejection_reason ??
              "Unknown",
          ],
          ["Proposed tool", tool.proposed_tool ?? "None"],
        ] as [string, string][])
      : []),
    ["Arguments", argumentsText(tool.arguments)],
    ["Result", resultText(tool)],
    ["Answer", answer],
    ["Selection", display(latency.selection, " ms")],
    ["Execution", display(latency.execution, " ms")],
    ["Answering", display(latency.answering, " ms")],
  ];
  return (
    <details className="tool-call">
      <summary>
        <Wrench size={13} /> Tool: {tool.tool ?? "none"}
        {rejected && " · rejected, searched documents"}
      </summary>
      <dl className="details">
        {rows.map(([label, value]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
    </details>
  );
}
