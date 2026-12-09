"""Shared command-line parsing; AI logic remains in the explicit service modules."""

import argparse
import json

from ai_service.context_builder import estimate_input_tokens
from ai_service.llm_provider import GenerationError
from ai_service.qdrant_schemas import MetadataFilter
from ai_service.rag_schemas import RagRequest
from ai_service.rag_service import open_rag_service
from ai_service.search import SearchInputError


def show(value):
    print(
        json.dumps(
            value.model_dump() if hasattr(value, "model_dump") else value,
            indent=2,
            ensure_ascii=False,
        )
    )


def run(mode):
    parser = argparse.ArgumentParser(description=f"Standalone RAG example: {mode}")
    parser.add_argument("question", nargs="?", help="Question (or enter it at the prompt)")
    parser.add_argument("--top-k", type=int)
    parser.add_argument("--min-similarity", type=float)
    parser.add_argument("--max-context-tokens", type=int)
    parser.add_argument("--document-id")
    parser.add_argument("--department")
    parser.add_argument("--category")
    args = parser.parse_args()
    with open_rag_service() as service:
        while True:
            question = args.question or input("Question (blank to quit): ").strip()
            if not question:
                return
            request = RagRequest(
                question=question,
                top_k=args.top_k,
                min_similarity=args.min_similarity,
                max_context_tokens=args.max_context_tokens,
                document_id=args.document_id,
                filters=MetadataFilter(department=args.department, category=args.category),
            )
            if mode in ("preview", "inspect"):
                preview = service.preview(request)
                # Includes exact message strings, original chunks, overlap-adjusted
                # context, source mappings, exclusions, estimates and actual metrics.
                show(preview)
            elif mode == "compare":
                messages = [
                    {"role": "system", "content": "Answer the user's question briefly."},
                    {"role": "user", "content": question},
                ]
                if (
                    estimate_input_tokens(messages) + service.settings.generation_max_output_tokens
                    > service.settings.generation_context_window
                ):
                    raise SearchInputError("Baseline question exceeds the context budget")
                print("WITHOUT RAG: general model knowledge; not evidence about your policies")
                try:
                    show(service.llm.generate(messages))
                except GenerationError as exc:
                    show({"error": str(exc), "execution_ms": exc.execution_ms})
                print("WITH RAG: retrieved policy context and validated source identifiers")
                show(service.ask(request))
            else:
                show(service.ask(request))
            if mode != "interactive":
                return
            args.question = None
