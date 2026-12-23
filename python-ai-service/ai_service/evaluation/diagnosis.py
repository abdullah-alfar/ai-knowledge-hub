"""Deterministic failure stage for every failed case; first matching rule wins."""

STAGES = ("retrieval", "context", "generation", "abstention", "error")


def diagnose(
    *,
    correct: bool,
    expected_status: str,
    actual_status: str | None,
    error: str | None,
    evidence_retrieved: list[bool],
    evidence_in_context: list[bool],
) -> str | None:
    """None for a correct case. Otherwise, in order:

    error       a call raised, timed out or generation failed
    abstention  an unanswerable case was answered
    generation  an unanswerable case produced invalid output (no evidence stages apply)
    retrieval   some required evidence was missing from the final retrieved chunks
    context     all evidence was retrieved, but some was lost by compression/budgeting
    generation  all evidence reached the context, but the answer was wrong or refused
    """
    if correct:
        return None
    if error is not None or actual_status in (None, "generation_failed"):
        return "error"
    if expected_status == "insufficient_context":
        return "abstention" if actual_status == "answered" else "generation"
    if not all(evidence_retrieved):
        return "retrieval"
    if not all(evidence_in_context):
        return "context"
    return "generation"
