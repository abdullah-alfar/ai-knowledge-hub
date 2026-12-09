"""Pure arithmetic examples: these coordinates are not model-generated embeddings."""

import argparse

from ai_service.similarity import cosine_similarity


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--left", nargs="+", type=float)
    parser.add_argument("--right", nargs="+", type=float)
    args = parser.parse_args()
    if (args.left is None) != (args.right is None):
        parser.error("Supply both --left and --right")
    pairs = (
        [(args.left, args.right)]
        if args.left is not None
        else [([1, 0], [1, 0]), ([1, 0], [0, 1]), ([1, 0], [-1, 0])]
    )
    try:
        for left, right in pairs:
            print(f"{left} versus {right}: {cosine_similarity(left, right):.6f}")
    except ValueError as exc:
        parser.exit(1, f"Invalid vectors: {exc}\n")


if __name__ == "__main__":
    main()
