"""Inspect real embedding coordinates without computing semantic similarity."""

import argparse
import math

import httpx
from pydantic import ValidationError

from ai_service.config import Settings
from ai_service.provider import OllamaEmbeddingProvider, ProviderError


def main():
    parser = argparse.ArgumentParser(description="Inspect dimensions and coordinates of a vector")
    parser.add_argument("text", nargs="?")
    args = parser.parse_args()
    text = args.text if args.text is not None else input("Enter text: ")
    try:
        with httpx.Client() as client:
            result = OllamaEmbeddingProvider(Settings(), client).embed(text)
        vector = result.vector
        print(f"Text: {text}\nModel: {result.model}\nDimensions: {result.dimensions}")
        print(f"First ten coordinates: {vector[:10]}")
        print(f"Minimum: {min(vector)}\nMaximum: {max(vector)}")
        print(f"L2 length: {math.sqrt(sum(number * number for number in vector))}")
        print(f"Metrics: {result.metrics.model_dump_json()}")
        print("Each coordinate is a learned feature, not a word or a named topic.")
    except (ProviderError, ValidationError) as exc:
        parser.exit(1, f"Embedding failed: {exc}\n")


if __name__ == "__main__":
    main()
