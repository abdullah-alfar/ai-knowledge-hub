"""Create a missing collection, or validate an existing one. Never recreates it."""

import json

from ai_service.qdrant_runtime import open_qdrant_service


def main():
    with open_qdrant_service() as service:
        print(json.dumps(service.collection_info(), indent=2))


if __name__ == "__main__":
    main()
