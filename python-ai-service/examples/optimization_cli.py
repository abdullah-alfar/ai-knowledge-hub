"""Visible optimization snapshots; the same pipeline as the API, no web server."""

import argparse
import json

from ai_service.config import Settings
from ai_service.rag_schemas import RagRequest
from ai_service.rag_service import open_rag_service

MODES = {
    "baseline": {},
    "rewrite": {"query_rewriting_enabled": True},
    "multi": {"multi_query_enabled": True},
    "compress": {"context_compression_enabled": True},
    "all": {
        "query_rewriting_enabled": True,
        "multi_query_enabled": True,
        "context_compression_enabled": True,
    },
}


def run(mode):
    parser = argparse.ArgumentParser(description=f"Query optimization: {mode}")
    parser.add_argument("--query", help="Omit for interactive input")
    parser.add_argument("--document-id", action="append", dest="document_ids")
    parser.add_argument("--collection", help="Defaults to QDRANT_CHUNK_COLLECTION")
    parser.add_argument("--strategy", choices=["semantic", "bm25", "hybrid"], default="hybrid")
    parser.add_argument("--candidate-top-k", type=int, default=20)
    parser.add_argument("--final-top-k", type=int, default=3)
    parser.add_argument("--query-count", type=int, default=3)
    parser.add_argument("--min-similarity", type=float, default=-1)
    parser.add_argument("--compression-min-similarity", type=float, default=0.35)
    parser.add_argument("--compression-target-ratio", type=float, default=0.6)
    parser.add_argument("--compression-min-sentences", type=int, default=2)
    parser.add_argument("--rerank", action="store_true")
    parser.add_argument(
        "--generate", action="store_true", help="Also generate answers; otherwise preview"
    )
    args = parser.parse_args()
    settings = Settings(**({"qdrant_chunk_collection": args.collection} if args.collection else {}))
    with open_rag_service(settings) as service:
        while question := (args.query or input("Question (blank to quit): ").strip()):
            for name in MODES if mode == "compare" else [mode]:
                request = RagRequest(
                    question=question,
                    document_ids=args.document_ids,
                    retrieval_strategy=args.strategy,
                    candidate_top_k=args.candidate_top_k,
                    final_top_k=args.final_top_k,
                    query_count=args.query_count,
                    min_similarity=args.min_similarity,
                    compression_min_similarity=args.compression_min_similarity,
                    compression_target_ratio=args.compression_target_ratio,
                    compression_min_sentences=args.compression_min_sentences,
                    reranking_enabled=args.rerank,
                    **{
                        "query_rewriting_enabled": False,
                        "multi_query_enabled": False,
                        "context_compression_enabled": False,
                        **MODES[name],
                    },
                )
                result = service.ask(request) if args.generate else service.preview(request)
                print(json.dumps({"mode": name, **result.model_dump(mode="json")}, indent=2))
            if args.query:
                break
