"""Read-only access to saved benchmark runs. Benchmarks themselves run from the CLI."""

from pathlib import Path

from fastapi import APIRouter, HTTPException

from ai_service.evaluation.storage import (
    InvalidRunId,
    RunNotFound,
    list_runs,
    load_judge,
    load_run,
)


def evaluation_router(settings) -> APIRouter:
    router = APIRouter(prefix="/internal/evaluation", tags=["Evaluation"])
    directory = Path(settings.evaluation_runs_directory)

    @router.get("/runs")
    def runs():
        return {"runs": list_runs(directory)}

    @router.get("/runs/{run_id}")
    def run(run_id: str):
        try:
            record = load_run(directory, run_id)
            judge = load_judge(directory, run_id)
        except InvalidRunId as exc:
            raise HTTPException(status_code=422, detail="Invalid run ID") from exc
        except RunNotFound as exc:
            raise HTTPException(status_code=404, detail="Run not found") from exc
        return {**record, "judge": judge}

    return router
