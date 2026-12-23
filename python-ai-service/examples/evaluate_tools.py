"""Evaluate tool selection against the real local model (Phase 4.8).

Usage: uv run python examples/evaluate_tools.py [--output PATH]
Calls Ollama (qwen2.5:3b) once per labeled case through the same select_tool()
used by POST /tools/select. Labels are never changed by this script.
"""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx

from ai_service.config import Settings
from ai_service.evaluation.storage import write_json_atomic
from ai_service.evaluation.tool_selection import CASES_PATH, load_cases, score_case, summarize
from ai_service.llm_provider import OllamaLLMProvider
from ai_service.tools import SELECTION_PROMPT_VERSION, select_tool


def pct(value):
    return "n/a" if value is None else f"{value * 100:.1f}%"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    cases = load_cases()
    settings = Settings()
    started = datetime.now(UTC)
    results = []
    with httpx.Client() as client:
        llm = OllamaLLMProvider(settings, client)
        for case in cases.cases:
            selection = select_tool(case.question, llm)
            row = score_case(case, selection)
            results.append(row)
            mark = "ok " if row["tool_correct"] and row["arguments_correct"] else "BAD"
            print(
                f"{mark} {case.id:14} {row['status']:8} {row['selected_tool'] or '-':16} "
                f"{json.dumps(row['selected_arguments'])} {row['reason'] or ''} "
                f"{(row['latency_ms'] or 0):.0f} ms",
                flush=True,
            )
    summary = summarize(results)
    print()
    print(f"Model: {settings.generation_model}  prompt: {SELECTION_PROMPT_VERSION}")
    print(f"Unreviewed labels: {sum(not c.reviewed for c in cases.cases)} of {len(cases.cases)}")
    print(f"Tool accuracy (exact selection): {pct(summary['tool_accuracy'])}")
    print(f"Tool accuracy (after fallback):  {pct(summary['effective_tool_accuracy'])}")
    print(f"Argument accuracy (all cases):   {pct(summary['argument_accuracy'])}")
    print(
        f"Argument accuracy (right tool):  {pct(summary['argument_accuracy_given_correct_tool'])}"
    )
    print(
        f"Rejections: {summary['rejections']}   "
        f"median latency: {summary['median_latency_ms']:.0f} ms"
    )
    for title, key in (("Per tool", "per_tool"), ("Per language", "per_language")):
        print(title)
        for name, row in summary[key].items():
            print(
                f"  {name:18} n={row['cases']:2}  tool {pct(row['tool_accuracy']):>6}  "
                f"after fallback {pct(row['effective_tool_accuracy']):>6}  "
                f"arguments {pct(row['argument_accuracy']):>6}"
            )
    print("Wrong selections")
    for row in summary["wrong_selections"]:
        print(
            f"  {row['id']}: expected {row['expected_tool']} "
            f"{json.dumps(row['expected_arguments'])}"
            f" -> {row['status']} {row['selected_tool']} {json.dumps(row['selected_arguments'])}"
            f" {row['reason'] or ''} {row['invalid_fields'] or ''}"
        )
    output = args.output or (
        CASES_PATH.parent / "tool_runs" / f"{started.strftime('%Y%m%dT%H%M%SZ')}.json"
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    write_json_atomic(
        output,
        {
            "started_at": started.isoformat(),
            "model": settings.generation_model,
            "prompt_version": SELECTION_PROMPT_VERSION,
            "cases_version": cases.version,
            "summary": summary,
            "results": results,
        },
    )
    print(f"Saved {output}")


if __name__ == "__main__":
    main()
