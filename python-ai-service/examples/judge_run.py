#!/usr/bin/env python3
"""LLM-judge estimates (faithfulness, answer relevance) for a saved run.

Uses the existing generation model, so it judges its own answers and is biased.
Results go to <run_id>.judge.json, separate from the deterministic metrics.
"""

import argparse
from pathlib import Path

import httpx

from ai_service.config import Settings
from ai_service.evaluation.judge import DISCLAIMER, judge_run
from ai_service.evaluation.storage import load_run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    args = parser.parse_args()
    settings = Settings()
    directory = Path(settings.evaluation_runs_directory)
    run = load_run(directory, args.run_id)
    print(DISCLAIMER, flush=True)
    with httpx.Client() as http:
        record = judge_run(run, settings, http, directory, log=lambda s: print(s, flush=True))
    for config, agg in record["aggregates"].items():
        print(config, "faithfulness", agg["faithfulness"], "relevance", agg["answer_relevance"])


if __name__ == "__main__":
    main()
