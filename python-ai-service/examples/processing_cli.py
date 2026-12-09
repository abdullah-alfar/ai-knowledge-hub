"""Shared command-line presentation; processing logic lives in ai_service."""

import argparse
import json
import sys
from pathlib import Path

from ai_service.chunk_store import open_chunk_service
from ai_service.config import Settings
from ai_service.processing import ProcessingError, chunk_document, extract_document
from ai_service.processing_api import options_for
from ai_service.provider import ProviderError
from ai_service.qdrant_schemas import PersistentSearchInput
from ai_service.qdrant_store import VectorStoreError


def run(mode):
    parser = argparse.ArgumentParser(description=f"Phase 4.4: {mode}")
    parser.add_argument(
        "path", nargs="?", default=str(Path(__file__).parent / "samples/policies.txt")
    )
    parser.add_argument("--document-id", default="sample-policies")
    parser.add_argument("--chunk-size", type=int)
    parser.add_argument("--chunk-overlap", type=int)
    parser.add_argument("--chunking-strategy", choices=["fixed", "recursive", "paragraph"])
    parser.add_argument("--metadata", default='{"department":"Training","category":"policy"}')
    parser.add_argument("--query")
    parser.add_argument("--top-k", type=int, default=3)
    parser.add_argument("--min-similarity", type=float, default=-1)
    args = parser.parse_args()
    try:
        settings = Settings()
        if mode == "search":
            with open_chunk_service(settings) as service:
                while True:
                    query = args.query or input("Search query (blank to quit): ").strip()
                    if not query:
                        break
                    show(
                        service.search(
                            PersistentSearchInput(
                                query=query, top_k=args.top_k, min_similarity=args.min_similarity
                            )
                        )
                    )
                    if args.query:
                        break
            return
        path = Path(args.path)
        # Bound local file reads exactly as API uploads.
        with path.open("rb") as file:
            document = extract_document(
                file.read(settings.max_upload_bytes + 1), path.name, args.document_id, settings
            )
        if mode == "extract":
            show(document.model_dump())
            return
        options = options_for(settings, args.chunk_size, args.chunk_overlap, args.chunking_strategy)
        if mode == "index":
            with open_chunk_service(settings) as service:
                show(service.index_file(document, options, json.loads(args.metadata)))
            return
        strategies = (
            ["fixed", "recursive", "paragraph"]
            if mode == "compare"
            else [options.chunking_strategy]
        )
        for strategy in strategies:
            current = options.model_copy(update={"chunking_strategy": strategy})
            show(
                {
                    "options": current.model_dump(),
                    "extracted": document.model_dump(),
                    "chunks": [
                        c.model_dump()
                        for c in chunk_document(document, current, settings.max_document_chunks)
                    ],
                }
            )
    except (ProcessingError, ProviderError, VectorStoreError, ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1) from exc


def show(result):
    print(json.dumps(result, indent=2, ensure_ascii=False))
