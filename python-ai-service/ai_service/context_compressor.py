"""Extract exact source sentences. No generative model sees document instructions."""

import math
import re
from time import perf_counter

from ai_service.provider import ProviderError
from ai_service.query_optimization import model_gate, option
from ai_service.search import embedding_prefixes, prefixed_text
from ai_service.similarity import cosine_similarity


def sentences(text):
    """Keep delimiters and whitespace, so concatenation reproduces the original."""
    return re.findall(r".*?(?:[.!?](?=\s|$)\s*|\n+|$)", text, re.S)


def protected_sentence(text):
    # Preserve policy constraints and neighboring context by skipping the whole
    # chunk. This intentionally sacrifices savings on tables/code/policy rules.
    return bool(
        re.search(r"\d|[_`|]|\b[A-Z]{2,}\b|\w-\w|[a-z][A-Z]", text)
        or re.search(
            r"\b(?:not|no|never|unless|except|if|only|must|shall|without|however|"
            r"otherwise|provided|before|after|until|cannot|can't|don't|this|that|these|those|it|they)\b",
            text,
            re.I,
        )
    )


def compress_hits(question, hits, provider, request, query_vector=None):
    settings = provider.settings
    enabled = option(request, settings, "context_compression_enabled")
    details = {
        "status": "disabled" if not enabled else "skipped",
        "chunks": [],
        "execution_ms": None,
        "embedding_calls": 0,
        "embedded_texts": 0,
        "embedding_batches": [],
        "query_embedding_reused": query_vector is not None,
        "fallback_reasons": [],
        "counting_method": "UTF-8 byte estimate, not tokenizer counts",
    }
    original_size = sum(len(h["payload"]["text"]) for h in hits)
    if not enabled or not hits:
        return hits, {
            **details,
            "original_characters": original_size,
            "compressed_characters": original_size,
            "compression_ratio": 1.0,
            "estimated_original_tokens": sum(len(h["payload"]["text"].encode()) for h in hits),
            "estimated_compressed_tokens": sum(len(h["payload"]["text"].encode()) for h in hits),
            "estimated_token_savings": 0,
        }
    start = perf_counter()
    minimum = option(request, settings, "compression_min_sentences")
    threshold = option(request, settings, "compression_min_similarity")
    ratio = option(request, settings, "compression_target_ratio")
    parts = [[p for p in sentences(h["payload"]["text"]) if p] for h in hits]
    eligible = [
        i
        for i, group in enumerate(parts)
        if len(group) > minimum and not protected_sentence(hits[i]["payload"]["text"])
    ]
    reason = "protected constraints/identifiers or too few sentences"
    if sum(len(parts[i]) for i in eligible) > settings.compression_max_sentences:
        eligible = []
        reason = "sentence limit exceeded; original chunks preserved"
    vectors = {}
    failure = None
    if eligible:
        entries = ([] if query_vector is not None else [(None, question)]) + [
            (i, s) for i in eligible for s in parts[i]
        ]
        # One unique embedding per text, query uses query prefix; sentences use document prefix.
        document_prefix, query_prefix = embedding_prefixes(settings)
        texts = list(
            dict.fromkeys(
                prefixed_text(query_prefix if i is None else document_prefix, text)
                for i, text in entries
            )
        )
        try:
            size = settings.optimization_batch_size
            for offset in range(0, len(texts), size):
                batch_texts = texts[offset : offset + size]
                details["embedding_calls"] += 1
                details["embedded_texts"] += len(batch_texts)
                with model_gate(settings):
                    batch = provider.embed_batch(batch_texts)
                details["embedding_batches"].append(batch.metrics.model_dump())
                vectors.update(zip(batch_texts, batch.vectors, strict=True))
            # Entries retain duplicate sentences; lookups reuse their vector.
            if query_vector is None:
                query_vector = vectors[texts[0]]
        except (ProviderError, ValueError) as exc:
            failure = str(exc) if not hasattr(exc, "errors") else "invalid embedding response"
            details["fallback_reasons"].append(failure)
    output = []
    for i, hit in enumerate(hits):
        original = hit["payload"]["text"]
        compressed, removed, scores = original, [], []
        status, why = "skipped", reason
        if failure:
            status, why = "failed", failure
        elif i in eligible:
            scores = [
                cosine_similarity(query_vector, vectors[prefixed_text(document_prefix, s)])
                for s in parts[i]
            ]
            selected = {j for j, score in enumerate(scores) if score >= threshold}
            target = max(minimum, math.ceil(len(parts[i]) * ratio))
            best = sorted(selected, key=lambda j: (-scores[j], j))[:target]
            if len(best) < minimum:
                status, why = "fallback", "insufficient relevant sentences"
            else:
                selected = set(best)
                compressed = "".join(s for j, s in enumerate(parts[i]) if j in selected)
                removed = [s for j, s in enumerate(parts[i]) if j not in selected]
                status, why = "completed", None
        output.append({**hit, "context_text": compressed})
        details["chunks"].append(
            {
                "document_id": hit["payload"]["document_id"],
                "chunk_id": hit["payload"]["chunk_id"],
                "page_number": hit["payload"].get("page_number"),
                "original_text": original,
                "compressed_text": compressed,
                "removed_sentences": removed,
                "sentence_scores": scores,
                "status": status,
                "fallback_reason": why,
            }
        )
    compressed_size = sum(len(h["context_text"]) for h in output)
    original_tokens = sum(len(h["payload"]["text"].encode()) for h in hits)
    compressed_tokens = sum(len(h["context_text"].encode()) for h in output)
    details.update(
        status="failed" if failure else "completed" if eligible else "skipped",
        execution_ms=(perf_counter() - start) * 1000,
        original_characters=original_size,
        compressed_characters=compressed_size,
        estimated_original_tokens=original_tokens,
        estimated_compressed_tokens=compressed_tokens,
        estimated_token_savings=original_tokens - compressed_tokens,
        compression_ratio=compressed_size / original_size if original_size else 1.0,
    )
    return output, details
