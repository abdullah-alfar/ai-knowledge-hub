"""One bounded LLM call for rewriting and/or alternative query generation."""

import json
from threading import BoundedSemaphore
from time import perf_counter

from ai_service.llm_provider import GenerationError, OllamaLLMProvider
from ai_service.query_rewriter import PROMPT_VERSION, SYSTEM_PROMPT, QueryOutput, validate_query
from ai_service.search import SearchInputError

# Shared across requests/services in this Python process; no hidden parallel model calls.
_GATES = {}


def model_gate(settings):
    return _GATES.setdefault(
        settings.optimization_concurrency, BoundedSemaphore(settings.optimization_concurrency)
    )


def option(request, settings, name):
    value = getattr(request, name)
    return getattr(settings, name) if value is None else value


def optimize_queries(request, llm):
    settings = llm.settings
    rewrite = option(request, settings, "query_rewriting_enabled")
    multi = option(request, settings, "multi_query_enabled")
    count = option(request, settings, "query_count")
    if count > settings.max_query_count:
        raise SearchInputError("query_count exceeds the configured max_query_count")
    details = {
        "status": "disabled",
        "original_question": request.question,
        "rewritten_query": None,
        "generated_queries": [],
        "effective_queries": [request.question],
        "prompt_version": PROMPT_VERSION,
        "rewriting_enabled": rewrite,
        "multi_query_enabled": multi,
        "llm_calls": 0,
        "execution_ms": None,
        "usage": None,
        "fallback_reasons": [],
    }
    if multi and count == 1:
        return {
            **details,
            "status": "skipped",
            "fallback_reasons": ["query_count=1 reserves the only search for the original query"],
        }
    if not rewrite and not multi:
        return details
    if request.document_ids == []:
        return {**details, "status": "skipped", "fallback_reasons": ["empty authorized scope"]}
    start = perf_counter()
    # Generation options for answers must not inflate optimization CPU work.
    provider = OllamaLLMProvider(
        settings.model_copy(
            update={
                "generation_max_output_tokens": min(
                    settings.optimization_max_output_tokens, settings.generation_context_window // 2
                ),
                "generation_temperature": 0.0,
            }
        ),
        llm.client,
    )
    try:
        schema = QueryOutput.model_json_schema()
        schema["properties"]["queries"]["maxItems"] = count - 1 if multi else 0
        with model_gate(settings):
            details["llm_calls"] = 1
            result = provider.generate(
                [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {
                        "role": "user",
                        "content": json.dumps(
                            {
                                "question": request.question,
                                "rewriting": rewrite,
                                "alternative_count": count - 1 if multi else 0,
                            },
                            ensure_ascii=False,
                        ),
                    },
                ],
                schema,
            )
        details["usage"] = result["metrics"]
        if result.get("done_reason") == "length":
            raise ValueError("optimization output reached token limit")
        output = QueryOutput.model_validate_json(result["content"])
        if len(output.queries) > (count - 1 if multi else 0):
            raise ValueError("too many generated queries")
        rewritten = validate_query(output.rewritten_query, request.question) if rewrite else None
        details["rewritten_query"] = rewritten
        valid = []
        for query in output.queries:
            try:
                validated = validate_query(query, request.question)
                if " ".join(validated.casefold().split()) not in {
                    " ".join(q.casefold().split()) for q in [request.question, *valid]
                }:
                    valid.append(validated)
            except ValueError as exc:
                details["fallback_reasons"].append(str(exc))
        details["generated_queries"] = valid
        # Multi-query always keeps the original, then the rewrite, then alternatives.
        queries = [request.question, rewritten, *valid] if multi else [rewritten]
        seen = set()
        effective = []
        for query in queries:
            key = " ".join(query.casefold().split()) if query else ""
            if key and key not in seen:
                seen.add(key)
                effective.append(query)
        details["effective_queries"] = effective[:count] if multi else effective
        details["status"] = "partial" if details["fallback_reasons"] else "completed"
    except (GenerationError, ValueError) as exc:
        details["status"] = "failed"
        # Pydantic errors can echo untrusted content; expose only a safe reason.
        reason = "invalid optimization schema" if hasattr(exc, "errors") else str(exc)
        details["fallback_reasons"].append(reason)
        details["rewritten_query"] = None
        details["effective_queries"] = [request.question]
    details["execution_ms"] = (perf_counter() - start) * 1000
    return details
