"""Rank-preserving context selection with visible, conservative token estimates."""

import json

from ai_service.prompt_builder import build_prompt, output_schema
from ai_service.rag_schemas import ExcludedChunk, Source, TokenBudget
from ai_service.search import SearchInputError

# Ollama has no public tokenizer endpoint. Qwen uses byte-level BPE, so UTF-8 byte
# counts conservatively overestimate ordinary text tokens. This is NOT an exact
# tokenizer. Reserve extra room for the chat template and structured-output setup.
TEMPLATE_SAFETY_TOKENS = 256


def estimate_input_tokens(messages):
    return (
        sum(len(m["content"].encode("utf-8")) + 16 for m in messages)
        + len(json.dumps(output_schema()).encode("utf-8"))
        + TEMPLATE_SAFETY_TOKENS
    )


def render_context(sources):
    return json.dumps(
        [
            {**source.model_dump(exclude={"text", "context_text"}), "text": source.context_text}
            for source in sources
        ],
        ensure_ascii=False,
    )


def uncovered_text(payload, selected_ranges):
    """Remove already selected character intervals from the same document/page."""
    text = payload["text"]
    start, end = payload.get("start_char"), payload.get("end_char")
    if not isinstance(start, int) or not isinstance(end, int) or end - start != len(text):
        return text  # Never guess offsets for older/foreign payloads.
    key = (payload["document_id"], payload.get("page_number"))
    remaining = [(start, end)]
    for left, right in selected_ranges.get(key, []):
        pieces = []
        for a, b in remaining:
            if a < min(b, left):
                pieces.append((a, min(b, left)))
            if max(a, right) < b:
                pieces.append((max(a, right), b))
        remaining = pieces
    return "\n".join(text[a - start : b - start] for a, b in remaining)


def build_context(question, hits, settings, max_context_tokens, min_similarity):
    sources, excluded, seen, ranges = [], [], set(), {}
    base = estimate_input_tokens(build_prompt(question, render_context([])))
    available = settings.generation_context_window - settings.generation_max_output_tokens - base
    if available < 0:
        raise SearchInputError("Question and instructions exceed the generation context budget")
    limit = min(max_context_tokens, available)
    current = base
    for hit in hits:
        payload = hit["payload"]
        chunk_id = payload["chunk_id"]
        reason = None
        fingerprint = " ".join(payload["text"].split())
        if (
            min_similarity is not None
            and hit["similarity"] is not None
            and hit["similarity"] < min_similarity
        ):
            reason = "below_similarity_threshold"
        elif fingerprint in seen or any(s.chunk_id == chunk_id for s in sources):
            reason = "duplicate_chunk"
        compressed = hit.get("context_text")
        text = (
            compressed
            if compressed is not None and compressed != payload["text"]
            else uncovered_text(payload, ranges)
        )
        if reason is None and not text.strip():
            reason = "already_covered_overlap"
        if reason is not None:
            excluded.append(ExcludedChunk(chunk_id=chunk_id, reason=reason))
            continue
        source = Source(
            source_id=len(sources) + 1,
            document_id=payload["document_id"],
            chunk_id=chunk_id,
            filename=payload["filename"],
            page_number=payload.get("page_number"),
            similarity=hit["similarity"],
            text=payload["text"],
            context_text=text,
            metadata=payload.get("metadata", {}),
        )
        candidate = estimate_input_tokens(
            build_prompt(question, render_context([*sources, source]))
        )
        if candidate - base > limit:
            excluded.append(ExcludedChunk(chunk_id=chunk_id, reason="context_budget"))
            continue
        sources.append(source)
        seen.add(fingerprint)
        current = candidate
        start, end = payload.get("start_char"), payload.get("end_char")
        if (
            (compressed is None or compressed == payload["text"])
            and isinstance(start, int)
            and isinstance(end, int)
            and end - start == len(payload["text"])
        ):
            key = (payload["document_id"], payload.get("page_number"))
            ranges.setdefault(key, []).append((start, end))
    context = render_context(sources)
    return {
        "sources": sources,
        "excluded": excluded,
        "context": context,
        "messages": build_prompt(question, context),
        "token_budget": TokenBudget(
            context_window=settings.generation_context_window,
            reserved_output_tokens=settings.generation_max_output_tokens,
            requested_context_tokens=max_context_tokens,
            effective_context_tokens=limit,
            estimated_base_prompt_tokens=base,
            estimated_context_tokens=current - base,
            estimated_input_tokens=current,
            estimated_total_tokens=current + settings.generation_max_output_tokens,
            template_safety_tokens=TEMPLATE_SAFETY_TOKENS,
        ),
    }
