"""Compare related and unrelated text using real embeddings and Python cosine math."""

import argparse
import json

import httpx
from pydantic import ValidationError

from ai_service.config import Settings
from ai_service.provider import OllamaEmbeddingProvider, ProviderError
from ai_service.search import SemanticSearchService


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("texts", nargs="*", help="Two quoted texts, or omit for practical examples")
    args = parser.parse_args()
    if args.texts and len(args.texts) != 2:
        parser.error("Supply exactly two texts")
    pairs = (
        [args.texts]
        if args.texts
        else [
            (
                "How can I reset my password?",
                "I forgot my password and need to recover my account.",
            ),
            ("How can I reset my password?", "Employees receive twenty days of annual leave."),
        ]
    )
    reports = []
    try:
        with httpx.Client() as client:
            service = SemanticSearchService(OllamaEmbeddingProvider(Settings(), client))
            for left, right in pairs:
                result = service.compare(left, right)
                reports.append({"text_a": left, "text_b": right, **result.model_dump()})
        print(json.dumps(reports, indent=2))
    except (ProviderError, ValidationError, ValueError) as exc:
        parser.exit(1, f"Comparison failed: {exc}\n")


if __name__ == "__main__":
    main()
