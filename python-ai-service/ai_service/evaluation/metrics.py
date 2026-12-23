"""Pure deterministic metrics. None means "does not apply", never zero."""

import math
import re
from statistics import median as _median

from ai_service.evaluation.dataset import normalize


def precision_at_k(retrieved: list[str], relevant: set[str]) -> float | None:
    """Precision@k = |retrieved ∩ relevant| / |retrieved|.

    k is the number of chunks actually retrieved. None when the case has no relevant
    chunks (no required evidence) or nothing was retrieved (0/0 is undefined).
    """
    if not relevant or not retrieved:
        return None
    return sum(chunk in relevant for chunk in retrieved) / len(retrieved)


def recall_at_k(retrieved: list[str], evidence: list[list[str]]) -> float | None:
    """Recall@k = evidence items with ≥1 matching chunk retrieved / evidence items.

    Each evidence item may resolve to several chunks; any one of them counts.
    None when the case has no required evidence.
    """
    if not evidence:
        return None
    found = set(retrieved)
    return sum(bool(found & set(chunks)) for chunks in evidence) / len(evidence)


def reciprocal_rank(retrieved: list[str], relevant: set[str]) -> float | None:
    """RR = 1 / rank of the first relevant retrieved chunk (ranks start at 1), else 0.

    MRR is the mean of RR over cases with required evidence. None without evidence.
    """
    if not relevant:
        return None
    for rank, chunk in enumerate(retrieved, 1):
        if chunk in relevant:
            return 1 / rank
    return 0.0


def evidence_present(sources: list[tuple[str, str]], evidence: list[tuple[str, str]]):
    """For each (document_id, quote), whether a same-document text contains the quote."""
    texts = [(document, normalize(text)) for document, text in sources]
    return [
        any(document == doc and normalize(quote) in text for doc, text in texts)
        for document, quote in evidence
    ]


def context_recall(sources: list[tuple[str, str]], evidence: list[tuple[str, str]]):
    """Context recall = evidence quotes still present in the final context / evidence items.

    The final context is after compression and token budgeting, so a removed sentence
    or an excluded chunk counts as lost. None when the case has no required evidence.
    """
    if not evidence:
        return None
    present = evidence_present(sources, evidence)
    return sum(present) / len(present)


def fact_present(answer: str, variants: list[str]) -> bool:
    """String match of any variant after normalization.

    Alphanumeric edges must not touch other alphanumerics, so "22" does not match
    "122". This is string matching, not a factual judgement.
    """
    text = normalize(answer)
    for variant in variants:
        value = normalize(variant)
        left = r"(?<![0-9a-z])" if value[:1].isalnum() else ""
        right = r"(?![0-9a-z])" if value[-1:].isalnum() else ""
        if re.search(left + re.escape(value) + right, text):
            return True
    return False


def answer_correct(expected_status, actual_status, answer, expected_facts) -> bool:
    """Correct = actual status equals expected status AND every expected fact is present.

    expected_facts is a list of variant lists. Unanswerable cases have no facts, so a
    correct status alone suffices. String-based matching, not a full factual judge.
    """
    if actual_status != expected_status:
        return False
    return all(fact_present(answer or "", variants) for variants in expected_facts)


def cited_ids(answer: str | None) -> list[int]:
    """Distinct integer IDs in [n] markers, in order of first appearance."""
    seen = []
    for value in re.findall(r"\[(\d+)\]", answer or ""):
        if int(value) not in seen:
            seen.append(int(value))
    return seen


def citation_validity(cited: list[int], context_ids: list[int]) -> bool | None:
    """Valid = every cited ID exists among final context source IDs. None if nothing cited."""
    if not cited:
        return None
    return set(cited) <= set(context_ids)


def citation_support(cited, sources: dict[int, tuple[str, str]], evidence) -> bool | None:
    """Supported = at least one cited source contains a required evidence quote.

    sources maps source_id to (document_id, context_text). None when the case has no
    required evidence or no citations.
    """
    if not evidence or not cited:
        return None
    chosen = [sources[i] for i in cited if i in sources]
    return any(evidence_present(chosen, evidence)) if chosen else False


def rate(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def mean_coverage(values) -> dict:
    """Arithmetic mean over non-None values, with n = how many values were averaged."""
    present = [float(v) for v in values if v is not None]
    return {"mean": sum(present) / len(present) if present else None, "n": len(present)}


def median(values) -> float | None:
    present = [v for v in values if v is not None]
    return float(_median(present)) if present else None


def percentile(values, p: float) -> float | None:
    """Linear interpolation between closest ranks: x[f] + (x[c] - x[f]) * (h - f),
    where h = (n - 1) * p / 100, f = floor(h), c = ceil(h). None if empty."""
    data = sorted(v for v in values if v is not None)
    if not data:
        return None
    h = (len(data) - 1) * p / 100
    low, high = math.floor(h), math.ceil(h)
    return float(data[low] + (data[high] - data[low]) * (h - low))
