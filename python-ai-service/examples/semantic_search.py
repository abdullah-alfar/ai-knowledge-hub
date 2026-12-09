"""Index once, then search repeatedly without starting FastAPI."""

import argparse
import json
from pathlib import Path

import httpx
from pydantic import ValidationError

from ai_service.config import Settings
from ai_service.provider import OllamaEmbeddingProvider, ProviderError
from ai_service.search import SemanticSearchService
from ai_service.search_schemas import IndexInput


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--documents", type=Path, default=Path(__file__).with_name("documents.json")
    )
    parser.add_argument(
        "--query", action="append", help="Repeat for several queries; omit to interact"
    )
    parser.add_argument("--top-k", type=int)
    parser.add_argument("--min-similarity", type=float)
    args = parser.parse_args()
    try:
        documents = IndexInput.model_validate_json(args.documents.read_text()).documents
        with httpx.Client() as client:
            service = SemanticSearchService(OllamaEmbeddingProvider(Settings(), client))
            indexed = service.index(documents)
            if args.query:
                searches = [
                    service.search(query, args.top_k, args.min_similarity).model_dump()
                    for query in args.query
                ]
                print(json.dumps({"index": indexed.model_dump(), "searches": searches}, indent=2))
            else:
                print(indexed.model_dump_json(indent=2))
                print("Index ready. Enter a query; a blank line exits. Documents are reused.")
                while True:
                    try:
                        query = input("Search: ")
                    except EOFError:
                        break
                    if not query.strip():
                        break
                    result = service.search(query, args.top_k, args.min_similarity)
                    print(result.model_dump_json(indent=2))
    except (ProviderError, ValidationError, ValueError, OSError) as exc:
        parser.exit(1, f"Search failed: {exc}\n")


if __name__ == "__main__":
    main()
