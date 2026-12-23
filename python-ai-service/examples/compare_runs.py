#!/usr/bin/env python3
"""Compare two saved benchmark runs and list cases whose outcome changed."""

import argparse
from pathlib import Path

from ai_service.config import Settings
from ai_service.evaluation.compare import compare_runs, format_comparison
from ai_service.evaluation.storage import load_run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_a")
    parser.add_argument("run_b")
    args = parser.parse_args()
    directory = Path(Settings().evaluation_runs_directory)
    report = compare_runs(load_run(directory, args.run_a), load_run(directory, args.run_b))
    print(format_comparison(report))


if __name__ == "__main__":
    main()
