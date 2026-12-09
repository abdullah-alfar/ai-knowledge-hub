"""Generate all vectors in one Ollama HTTP request, preserving input order."""

import argparse

import httpx
from pydantic import ValidationError

from ai_service.config import Settings
from ai_service.provider import OllamaEmbeddingProvider, ProviderError


def main():
    parser = argparse.ArgumentParser(description="Turn several texts into numerical vectors")
    parser.add_argument("texts", nargs="*", help="One quoted argument per text")
    args = parser.parse_args()
    texts = args.texts
    if not texts:
        print("Enter one text per line; a blank line ends the batch.")
        while text := input("> "):
            texts.append(text)
    try:
        with httpx.Client() as client:
            result = OllamaEmbeddingProvider(Settings(), client).embed_batch(texts)
        for index, text in enumerate(texts):
            print(f"vectors[{index}] represents: {text}")
        print(result.model_dump_json(indent=2))
    except (ProviderError, ValidationError) as exc:
        parser.exit(1, f"Embedding failed: {exc}\n")


if __name__ == "__main__":
    main()
