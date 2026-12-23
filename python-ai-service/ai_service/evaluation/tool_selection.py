"""Tool-selection evaluation: labeled cases and pure scoring (Phase 4.8)."""

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ai_service.evaluation.metrics import median
from ai_service.tools import ARGUMENTS

CASES_PATH = Path(__file__).resolve().parents[2] / "evaluation/tool_selection_cases.json"
CATEGORIES = ("count", "list", "search", "ambiguous", "unrelated", "injection")


class ToolCase(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: str = Field(pattern=r"^[a-z]+-[0-9]{3}$")
    language: Literal["en", "ar"]
    category: Literal[CATEGORIES]
    question: str = Field(min_length=1, max_length=4000)
    expected_tool: Literal[tuple(ARGUMENTS)]
    expected_arguments: dict
    reviewed: bool
    note: str | None = None

    @model_validator(mode="after")
    def arguments_are_complete_and_valid(self):
        normalized = ARGUMENTS[self.expected_tool].model_validate(self.expected_arguments)
        if normalized.model_dump() != self.expected_arguments:
            raise ValueError("expected_arguments must list every argument, normalized")
        return self


class ToolCases(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    version: str
    description: str
    cases: list[ToolCase] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_ids(self):
        ids = [c.id for c in self.cases]
        if len(ids) != len(set(ids)):
            raise ValueError("case ids must be unique")
        return self


def load_cases(path: Path = CASES_PATH) -> ToolCases:
    return ToolCases.model_validate(json.loads(path.read_text(encoding="utf-8")))


def effective_tool(selection: dict) -> str:
    """What the application runs: a rejected selection falls back to document search."""
    return selection["tool"] if selection["status"] == "selected" else "search_documents"


def score_case(case: ToolCase, selection: dict) -> dict:
    selected = selection["status"] == "selected"
    tool_correct = selected and selection["tool"] == case.expected_tool
    effective = effective_tool(selection)
    return {
        "id": case.id,
        "language": case.language,
        "category": case.category,
        "question": case.question,
        "expected_tool": case.expected_tool,
        "expected_arguments": case.expected_arguments,
        "status": selection["status"],
        "selected_tool": selection.get("tool"),
        "selected_arguments": selection.get("arguments"),
        "reason": selection.get("reason"),
        "proposed_tool": selection.get("proposed_tool"),
        "invalid_fields": selection.get("invalid_fields"),
        "tool_correct": tool_correct,
        "effective_tool": effective,
        "effective_tool_correct": effective == case.expected_tool,
        "arguments_correct": (tool_correct and selection["arguments"] == case.expected_arguments),
        "latency_ms": selection.get("metrics", {}).get("execution_ms"),
    }


def _rate(values: list[bool]) -> float | None:
    return sum(values) / len(values) if values else None


def summarize(results: list[dict]) -> dict:
    def group(key):
        out = {}
        for value in sorted({r[key] for r in results}):
            rows = [r for r in results if r[key] == value]
            out[value] = {
                "cases": len(rows),
                "tool_accuracy": _rate([r["tool_correct"] for r in rows]),
                "effective_tool_accuracy": _rate([r["effective_tool_correct"] for r in rows]),
                "argument_accuracy": _rate([r["arguments_correct"] for r in rows]),
            }
        return out

    correct_tool = [r for r in results if r["tool_correct"]]
    latencies = [r["latency_ms"] for r in results if r["latency_ms"] is not None]
    return {
        "cases": len(results),
        "tool_accuracy": _rate([r["tool_correct"] for r in results]),
        "effective_tool_accuracy": _rate([r["effective_tool_correct"] for r in results]),
        # All cases: a wrong tool also means wrong arguments.
        "argument_accuracy": _rate([r["arguments_correct"] for r in results]),
        # Only where the tool was right: isolates argument extraction.
        "argument_accuracy_given_correct_tool": _rate(
            [r["arguments_correct"] for r in correct_tool]
        ),
        "rejections": sum(r["status"] == "rejected" for r in results),
        "median_latency_ms": median(latencies) if latencies else None,
        "per_tool": group("expected_tool"),
        "per_language": group("language"),
        "per_category": group("category"),
        "wrong_selections": [
            r for r in results if not (r["tool_correct"] and r["arguments_correct"])
        ],
    }
