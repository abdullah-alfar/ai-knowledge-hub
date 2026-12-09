"""Qdrant combines metadata conditions with vector retrieval; no Python post-filtering."""

import argparse
import json

from ai_service.qdrant_runtime import open_qdrant_service
from ai_service.qdrant_schemas import MetadataFilter, PersistentSearchInput


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--query", help="Omit to enter your own query interactively")
    parser.add_argument("--department", help="Exact, case-sensitive match: HR, IT or Database")
    parser.add_argument("--category", help="Exact match, e.g. policy, support or administration")
    parser.add_argument("--top-k", type=int)
    parser.add_argument("--min-similarity", type=float)
    args = parser.parse_args()
    query = args.query or input("Search: ")
    body = PersistentSearchInput(
        query=query,
        top_k=args.top_k,
        min_similarity=args.min_similarity,
        filters=MetadataFilter(department=args.department, category=args.category),
    )
    with open_qdrant_service() as service:
        print(json.dumps(service.search(body), indent=2))


if __name__ == "__main__":
    main()
