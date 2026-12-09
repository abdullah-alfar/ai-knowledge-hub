"""Upsert documents; running again reuses stored embeddings for unchanged text."""

import argparse
import json
from pathlib import Path

from ai_service.qdrant_runtime import open_qdrant_service
from ai_service.qdrant_schemas import PersistentIndexInput


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--documents", type=Path, default=Path(__file__).with_name("qdrant_documents.json")
    )
    args = parser.parse_args()
    documents = PersistentIndexInput.model_validate_json(args.documents.read_text()).documents
    with open_qdrant_service() as service:
        print(json.dumps(service.index(documents), indent=2))


if __name__ == "__main__":
    main()
