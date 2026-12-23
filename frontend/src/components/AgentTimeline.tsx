import { Wrench, CheckCircle2, XCircle, Ban, Repeat, Flag } from "lucide-react";
import type { AgentRun, AgentStep } from "../types";
import { display } from "../api";
import { Badge } from "./ui/primitives";

/** Polling interval for a run: poll while it is queued or running, stop once it ends. */
export function pollInterval(run: AgentRun | undefined): number | false {
  return !run || run.active ? 1500 : false;
}

export const OUTCOMES: Record<string, string> = {
  queued: "Queued",
  running: "Running",
  completed: "Completed",
  max_steps: "Stopped: step limit reached",
  timeout: "Stopped: time limit reached",
  repeated_step: "Stopped: repeated tool call",
  ungrounded_answer: "Stopped: answer not supported by tool results",
  failed: "Stopped: failed",
};

const STEP_STATUS: Record<AgentStep["status"], string> = {
  succeeded: "Succeeded",
  error: "Tool error",
  rejected: "Rejected, not executed",
  repeated: "Repeated, not executed",
  ungrounded: "Answer rejected: ungrounded",
  accepted: "Final answer accepted",
};

function Icon({ step }: { step: AgentStep }) {
  if (step.type === "final")
    return step.status === "accepted" ? (
      <Flag size={15} />
    ) : (
      <XCircle size={15} />
    );
  if (step.status === "succeeded") return <CheckCircle2 size={15} />;
  if (step.status === "repeated") return <Repeat size={15} />;
  if (step.status === "rejected") return <Ban size={15} />;
  return <XCircle size={15} />;
}

function json(value: unknown) {
  return JSON.stringify(value, null, 2);
}

function duration(step: AgentStep) {
  const l = step.latency_ms;
  const total = (l?.model ?? 0) + (l?.execution ?? 0);
  return l ? display(total, " ms") : "Unavailable";
}

/** The tool calls and their results as saved. No model reasoning is shown or claimed. */
export function AgentTimeline({ run }: { run: AgentRun }) {
  const steps = run.steps ?? [];
  return (
    <ol className="agent-timeline" aria-label="Agent steps">
      {steps.map((step) => (
        <li
          key={step.number}
          className={`agent-step agent-step-${step.status}`}
          data-testid={`agent-step-${step.number}`}
        >
          <div className="agent-step-head">
            <Icon step={step} />
            <strong>
              Step {step.number}:{" "}
              {step.type === "final"
                ? "final answer"
                : (step.tool ?? "unknown")}
            </strong>
            <Badge className={`status-${step.status}`}>
              {STEP_STATUS[step.status] ?? step.status}
            </Badge>
            <small>{duration(step)}</small>
          </div>
          {step.type === "tool_call" && (
            <div className="agent-step-body">
              <div>
                <span className="muted">Arguments</span>
                <pre>{json(step.arguments ?? {})}</pre>
              </div>
              {step.result && (
                <div>
                  <span className="muted">
                    Result
                    {step.truncated &&
                      " (shortened before it was sent to the model)"}
                  </span>
                  <pre>{json(step.result)}</pre>
                </div>
              )}
            </div>
          )}
          {step.error && (
            <p className="agent-step-error">
              <Wrench size={13} /> {step.error.replaceAll("_", " ")}
            </p>
          )}
        </li>
      ))}
      {run.active && (
        <li className="agent-step agent-step-pending" role="status">
          <span className="spinner" />
          {run.status === "queued"
            ? "Waiting for a worker…"
            : `Running step ${steps.length + 1} of at most ${run.limits.max_steps}…`}
        </li>
      )}
    </ol>
  );
}

export function AgentAnswer({ run }: { run: AgentRun }) {
  if (run.active) return null;
  return (
    <div
      className={`agent-answer ${run.stopped_early ? "agent-answer-partial" : ""}`}
    >
      {run.stopped_early && (
        <p role="alert" className="agent-stopped">
          {OUTCOMES[run.status] ?? run.status}. This is not a complete answer.
        </p>
      )}
      {/* Plain text: model output and filenames are untrusted, so no Markdown links. */}
      <p className="agent-answer-text">{run.answer}</p>
      <small className="muted">
        {run.answer_source === "summary"
          ? "Deterministic summary of the tool results"
          : "Model answer, checked against the tool results"}{" "}
        · {run.step_count} step{run.step_count === 1 ? "" : "s"} ·{" "}
        {display(run.latency_ms, " ms")}
      </small>
    </div>
  );
}
