"""Validated labels. Evidence quotes resolve to chunk IDs at run time, never stored IDs."""

import hashlib
import json
import re
import unicodedata
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

EVALUATION_DIRECTORY = Path(__file__).resolve().parents[2] / "evaluation"
CORPUS_DIRECTORY = EVALUATION_DIRECTORY / "corpus"
DATASET_PATH = EVALUATION_DIRECTORY / "dataset.json"
CATEGORIES = (
    "direct",
    "synonym_paraphrase",
    "exact_identifier",
    "multi_fact",
    "negation_exception",
    "related_unanswerable",
    "unrelated",
    "prompt_injection",
)


class DatasetError(ValueError):
    pass


class EvidenceResolutionError(DatasetError):
    pass


def normalize(text: str) -> str:
    """NFKC, straight quotes/hyphens, casefold and collapsed whitespace."""
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"[\u2018\u2019\u201b]", "'", text)
    text = re.sub(r"[\u201c\u201d\u201f]", '"', text)
    text = re.sub(r"[\u2010-\u2014\u2212]", "-", text)
    return " ".join(text.casefold().split())


def _nonblank(value: str) -> str:
    if not value.strip():
        raise ValueError("must not be blank")
    return value


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    document_id: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=128)
    quote: str = Field(min_length=3, max_length=300)

    _quote = field_validator("quote")(_nonblank)


class ExpectedFact(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    description: str = Field(min_length=1, max_length=200)
    variants: list[str] = Field(min_length=1, max_length=20)

    @field_validator("variants")
    @classmethod
    def distinct_variants(cls, values):
        normalized = [normalize(_nonblank(v)) for v in values]
        if len(set(normalized)) != len(normalized):
            raise ValueError("fact variants must be distinct")
        return values


class EvaluationCase(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: str = Field(pattern=r"^[a-z]+(?:_[a-z]+)*-[0-9]{3}$")
    question: str = Field(min_length=1, max_length=4000)
    category: Literal[CATEGORIES]
    expected_status: Literal["answered", "insufficient_context"]
    required_evidence: list[Evidence] = Field(max_length=10)
    expected_facts: list[ExpectedFact] = Field(max_length=10)
    notes: str = Field(max_length=2000)
    reviewed: bool

    _question = field_validator("question")(_nonblank)

    @model_validator(mode="after")
    def consistent_labels(self):
        if self.expected_status == "answered" and not (
            self.required_evidence and self.expected_facts
        ):
            raise ValueError("answered cases need required_evidence and expected_facts")
        if self.expected_status == "insufficient_context" and self.expected_facts:
            raise ValueError("insufficient_context cases must not list expected_facts")
        return self


class EvaluationDataset(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    version: str = Field(min_length=1, max_length=100)
    description: str = Field(max_length=2000)
    cases: list[EvaluationCase] = Field(min_length=1, max_length=1000)

    @model_validator(mode="after")
    def unique_ids(self):
        ids = [case.id for case in self.cases]
        if len(set(ids)) != len(ids):
            raise ValueError("case IDs must be unique")
        return self

    def reviewed_counts(self):
        reviewed = sum(case.reviewed for case in self.cases)
        return {"reviewed": reviewed, "unreviewed": len(self.cases) - reviewed}


def load_corpus(directory: Path = CORPUS_DIRECTORY) -> dict[str, str]:
    """Document ID = Markdown filename stem."""
    corpus = {p.stem: p.read_text(encoding="utf-8") for p in sorted(directory.glob("*.md"))}
    if not corpus:
        raise DatasetError(f"No corpus documents in {directory}")
    return corpus


def load_dataset(path: Path = DATASET_PATH, corpus: dict[str, str] | None = None):
    try:
        dataset = EvaluationDataset.model_validate_json(Path(path).read_bytes())
    except ValidationError as exc:
        raise DatasetError(f"Invalid dataset {path}: {exc}") from exc
    if corpus is not None:
        for case in dataset.cases:
            for item in case.required_evidence:
                if item.document_id not in corpus:
                    raise DatasetError(f"{case.id}: unknown document {item.document_id}")
                if normalize(item.quote) not in normalize(corpus[item.document_id]):
                    raise DatasetError(f"{case.id}: quote not found in {item.document_id}")
    return dataset


def sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def corpus_sha256(directory: Path = CORPUS_DIRECTORY) -> str:
    entries = [[p.name, sha256_file(p)] for p in sorted(directory.glob("*.md"))]
    return hashlib.sha256(json.dumps(entries).encode()).hexdigest()


def resolve_evidence(dataset: EvaluationDataset, payloads) -> dict[str, list[list[str]]]:
    """Map each case's evidence items to the chunk IDs whose text contains the quote.

    Fails loudly when any quote matches no chunk, e.g. after re-chunking splits it.
    """
    by_document = {}
    for payload in payloads:
        by_document.setdefault(payload["document_id"], []).append(payload)
    resolved = {}
    for case in dataset.cases:
        items = []
        for index, item in enumerate(case.required_evidence):
            quote = normalize(item.quote)
            matches = sorted(
                p["chunk_id"]
                for p in by_document.get(item.document_id, [])
                if quote in normalize(p["text"])
            )
            if not matches:
                raise EvidenceResolutionError(
                    f"{case.id}: evidence {index} ({item.document_id}) matches no chunk"
                )
            items.append(matches)
        resolved[case.id] = items
    return resolved
