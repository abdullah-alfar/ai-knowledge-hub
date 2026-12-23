#!/usr/bin/env python3
"""Read-only point counts and payload/vector hashes of every Qdrant collection."""

import argparse
import hashlib
import json
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from ai_service.config import Settings
from ai_service.qdrant_runtime import make_qdrant_client


def snapshot(client, exclude_prefix):
    output = {}
    for collection in sorted(c.name for c in client.get_collections().collections):
        if exclude_prefix and collection.startswith(exclude_prefix):
            continue
        rows, offset = [], None
        while True:
            batch, offset = client.scroll(
                collection, offset=offset, limit=256, with_payload=True, with_vectors=True
            )
            rows.extend(r.model_dump(mode="json") for r in batch)
            if offset is None:
                break
        rows.sort(key=lambda r: str(r["id"]))
        output[collection] = {
            "points": client.count(collection, exact=True).count,
            "sha256": hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest(),
        }
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exclude-prefix", default="phase_4_7_3_evaluation")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    with closing(make_qdrant_client(Settings())) as client:
        data = {
            "taken_at": datetime.now(UTC).isoformat(),
            "excluded_prefix": args.exclude_prefix,
            "collections": snapshot(client, args.exclude_prefix),
        }
    text = json.dumps(data, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
