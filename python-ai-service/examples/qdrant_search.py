"""Search persisted documents. Start qdrant_index.py once before using this example."""

import argparse
import json

from ai_service.qdrant_runtime import open_qdrant_service
from ai_service.qdrant_schemas import PersistentSearchInput


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--query", action="append", help="Repeat this option or omit for interactive input"
    )
    parser.add_argument("--top-k", type=int)
    parser.add_argument("--min-similarity", type=float)
    parser.add_argument("--exact", action="store_true", help="Ask Qdrant for exhaustive search")
    args = parser.parse_args()
    with open_qdrant_service() as service:

        def search(query):
            result = service.search(
                PersistentSearchInput(
                    query=query,
                    top_k=args.top_k,
                    min_similarity=args.min_similarity,
                    exact=args.exact,
                )
            )
            print(json.dumps(result, indent=2))

        if args.query:
            for query in args.query:
                search(query)
        else:
            print("Enter a query; a blank line exits. Stored document embeddings are reused.")
            while True:
                try:
                    query = input("Search: ")
                except EOFError:
                    break
                if not query.strip():
                    break
                search(query)


if __name__ == "__main__":
    main()
