"""Inspect collection metadata and page through payloads without downloading vectors."""

import argparse
import json

from ai_service.qdrant_runtime import open_qdrant_service


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--id", help="Retrieve a single business document identifier")
    parser.add_argument("--limit", type=int, default=3)
    parser.add_argument("--offset", help="next_offset from the previous page")
    args = parser.parse_args()
    with open_qdrant_service() as service:
        print(
            json.dumps(
                {
                    "collection": service.collection_info(),
                    "data": service.get(args.id)
                    if args.id
                    else service.list_documents(args.limit, args.offset),
                },
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
