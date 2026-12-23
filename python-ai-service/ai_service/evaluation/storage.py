"""Run files: strict IDs (no path traversal), atomic writes, read-only listing."""

import json
import os
import re
import secrets
from datetime import UTC, datetime
from pathlib import Path

RUN_ID_PATTERN = re.compile(r"^[0-9]{8}T[0-9]{6}Z-[0-9a-f]{6}$")


class RunNotFound(LookupError):
    pass


class InvalidRunId(ValueError):
    pass


def new_run_id(now: datetime | None = None) -> str:
    now = now or datetime.now(UTC)
    return f"{now.strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(3)}"


def run_path(directory: Path, run_id: str, suffix: str = ".json") -> Path:
    """Only IDs matching RUN_ID_PATTERN; the resolved path must stay inside directory."""
    if not isinstance(run_id, str) or not RUN_ID_PATTERN.fullmatch(run_id):
        raise InvalidRunId("Invalid run ID")
    root = Path(directory).resolve()
    path = (root / f"{run_id}{suffix}").resolve()
    if path.parent != root:
        raise InvalidRunId("Invalid run ID")
    return path


def write_json_atomic(path: Path, data) -> None:
    """Write a sibling temporary file, then rename; readers never see a partial file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{secrets.token_hex(4)}.tmp")
    temporary.write_text(json.dumps(data, indent=1, ensure_ascii=False, allow_nan=False))
    os.replace(temporary, path)


def load_run(directory: Path, run_id: str) -> dict:
    path = run_path(directory, run_id)
    if not path.is_file():
        raise RunNotFound(run_id)
    return json.loads(path.read_text())


def load_judge(directory: Path, run_id: str) -> dict | None:
    path = run_path(directory, run_id, ".judge.json")
    return json.loads(path.read_text()) if path.is_file() else None


def summary(run: dict, judged: bool) -> dict:
    return {
        "run_id": run.get("run_id"),
        "created_at": run.get("created_at"),
        "completed_at": run.get("completed_at"),
        "status": run.get("status"),
        "git_commit": (run.get("git") or {}).get("commit"),
        "dataset_sha256": (run.get("dataset") or {}).get("sha256"),
        "reviewed": (run.get("dataset") or {}).get("reviewed"),
        "unreviewed": (run.get("dataset") or {}).get("unreviewed"),
        "configurations": [c.get("name") for c in run.get("configurations", [])],
        "case_results": len(run.get("results", [])),
        "judge_available": judged,
    }


def list_runs(directory: Path) -> list[dict]:
    root = Path(directory)
    if not root.is_dir():
        return []
    runs = []
    for path in root.glob("*.json"):
        if not RUN_ID_PATTERN.fullmatch(path.stem):
            continue  # Skips judge files, temporaries and anything unexpected.
        try:
            run = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        runs.append(summary(run, run_path(root, path.stem, ".judge.json").is_file()))
    return sorted(runs, key=lambda r: r["run_id"] or "", reverse=True)
