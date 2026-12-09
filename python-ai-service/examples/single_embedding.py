"""Run from the Python project: uv run python examples/single_embedding.py 'Your text'"""

import argparse

import httpx
from pydantic import ValidationError

from ai_service.config import Settings
from ai_service.provider import OllamaEmbeddingProvider, ProviderError


def main():
    parser = argparse.ArgumentParser(description="Turn one text into a numerical vector")
    parser.add_argument("text", nargs="?", help="Text to embed; omitted means interactive input")
    args = parser.parse_args()
    text = args.text if args.text is not None else input("Enter text: ")
    try:
        with httpx.Client() as client:
            result = OllamaEmbeddingProvider(Settings(), client).embed(text)
        print(f"Text: {text}")
        print(result.model_dump_json(indent=2))
    except (ProviderError, ValidationError) as exc:
        parser.exit(1, f"Embedding failed: {exc}\n")


if __name__ == "__main__":
    main()
