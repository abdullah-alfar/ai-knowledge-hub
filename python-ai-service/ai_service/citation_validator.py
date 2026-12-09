"""Check reference syntax and membership, not factual entailment."""

import re

from ai_service.rag_schemas import GeneratedAnswer, Source


class CitationError(ValueError):
    pass


def validate_citations(answer: GeneratedAnswer, sources: list[Source]) -> list[int]:
    references = re.findall(r"\[([^\[\]]*)\]", answer.answer)
    if any(not re.fullmatch(r"[1-9][0-9]*", value) for value in references):
        raise CitationError("Citations must use individual positive source IDs, such as [1]")
    ids = sorted({int(value) for value in references})
    allowed = {source.source_id for source in sources}
    if not set(ids) <= allowed:
        raise CitationError("Generated citation refers to a source outside the selected context")
    if answer.status == "answered" and not ids:
        raise CitationError("An answered response must cite at least one selected source")
    # Reject unmatched bracket attempts too; documents can contain hostile citation text.
    stripped = re.sub(r"\[[1-9][0-9]*\]", "", answer.answer)
    if "[" in stripped or "]" in stripped:
        raise CitationError("Malformed citation brackets")
    if not any(character.isalnum() for character in stripped):
        raise CitationError("Generated answer contains no answer text beyond citations")
    return ids
