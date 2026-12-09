"""Standalone retrieval inspection. Uses the same service as the API, without FastAPI."""

import argparse
import json
import sys

from ai_service.lexical_cache import invalidate
from ai_service.provider import ProviderError
from ai_service.qdrant_store import VectorStoreError
from ai_service.rag_schemas import RagRequest
from ai_service.rag_service import open_rag_service


def run(mode):
    parser = argparse.ArgumentParser(description=f"Advanced retrieval: {mode}")
    parser.add_argument("--query", help="Omit for interactive questions")
    parser.add_argument("--document-id", action="append", dest="document_ids")
    parser.add_argument("--department")
    parser.add_argument("--category")
    parser.add_argument("--candidate-top-k", type=int, default=20)
    parser.add_argument("--final-top-k", type=int, default=5)
    parser.add_argument("--min-similarity", type=float, default=-1)
    parser.add_argument("--bm25-k1", type=float, default=1.5)
    parser.add_argument("--bm25-b", type=float, default=0.75)
    parser.add_argument("--rrf-k", type=int, default=60)
    parser.add_argument("--rebuild-keywords", action="store_true")
    args = parser.parse_args()
    try:
        with open_rag_service() as service:
            if args.rebuild_keywords:
                invalidate(service.chunks)
            while True:
                question = args.query or input("Question (blank to quit): ").strip()
                if not question:
                    break
                modes = (
                    [("semantic", False), ("bm25", False), ("hybrid", False), ("hybrid", True)]
                    if mode == "compare"
                    else [("bm25" if mode == "bm25" else "hybrid", mode == "rerank")]
                )
                for strategy, rerank in modes:
                    request = RagRequest(
                        question=question,
                        retrieval_strategy=strategy,
                        document_ids=args.document_ids,
                        filters={
                            k: v
                            for k, v in {
                                "department": args.department,
                                "category": args.category,
                            }.items()
                            if v
                        },
                        candidate_top_k=args.candidate_top_k,
                        final_top_k=args.final_top_k,
                        min_similarity=args.min_similarity,
                        bm25_k1=args.bm25_k1,
                        bm25_b=args.bm25_b,
                        rrf_k=args.rrf_k,
                        reranking_enabled=rerank,
                    )
                    print(
                        json.dumps(
                            {
                                "strategy": strategy,
                                "reranking": rerank,
                                **service.retrieval.retrieve(request),
                            },
                            indent=2,
                        )
                    )
                if args.query:
                    break
    except (ProviderError, VectorStoreError, ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
