#!/usr/bin/env python3
"""Run the Phase 4.7.3 benchmark sequentially through the existing RAG pipeline.

No FastAPI. Uses only the dedicated evaluation collection. Each case result is saved
as soon as it completes, so an interrupted run keeps its data.
"""

import argparse
from pathlib import Path

from ai_service.config import Settings
from ai_service.evaluation.dataset import load_corpus, load_dataset
from ai_service.evaluation.runner import CONFIGURATIONS, DEFAULT_COLLECTION, run_benchmark
from ai_service.rag_service import open_rag_service

REPOSITORY = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config",
        action="append",
        choices=list(CONFIGURATIONS),
        help="Repeat to select several; default: all 8",
    )
    parser.add_argument("--case", action="append", help="Case ID; repeat for several")
    parser.add_argument(
        "--collection", default=DEFAULT_COLLECTION, help="Must start with phase_4_7_3_evaluation"
    )
    parser.add_argument("--no-warmup", action="store_true")
    parser.add_argument(
        "--no-cold-start",
        action="store_true",
        help="Skip unloading Ollama models to measure cold load",
    )
    args = parser.parse_args()
    # Cached reranker only: the benchmark never downloads models.
    settings = Settings(qdrant_chunk_collection=args.collection, reranker_local_files_only=True)
    corpus = load_corpus()
    dataset = load_dataset(corpus=corpus)
    counts = dataset.reviewed_counts()
    print(
        f"dataset {dataset.version}: {counts['reviewed']} reviewed, "
        f"{counts['unreviewed']} unreviewed",
        flush=True,
    )
    with open_rag_service(settings) as service:
        run = run_benchmark(
            service,
            dataset,
            corpus=corpus,
            settings=settings,
            runs_directory=Path(settings.evaluation_runs_directory),
            configs=args.config or list(CONFIGURATIONS),
            case_ids=args.case,
            http=service.llm.client,
            repository=REPOSITORY,
            warmup=not args.no_warmup,
            cold_start=not args.no_cold_start,
            log=lambda line: print(line, flush=True),
        )
    for name, agg in run.record["aggregates"].items():
        c = agg["answer_correctness"]
        print(f"{name:20} correct {c['mean']} (n={c['n']}) median {agg['latency_ms']['median']} ms")
    print(run.path)


if __name__ == "__main__":
    main()
