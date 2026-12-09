"""Contracts for the persistent API, separate from the Phase 4.2 contracts."""

import json

from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

from ai_service.search_schemas import Document, SearchInput


class PersistentDocument(Document):
    metadata: dict[str, JsonValue] = Field(default_factory=dict)

    @field_validator("metadata")
    @classmethod
    def validate_metadata(cls, value: dict) -> dict:
        # JSON permits nested metadata, but NaN and infinity are not valid JSON.
        json.dumps(value, allow_nan=False)
        for key in ("department", "category"):
            if key in value and (not isinstance(value[key], str) or not value[key].strip()):
                raise ValueError(f"Metadata {key} must be a nonblank string")
        return value


class PersistentIndexInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    documents: list[PersistentDocument] = Field(min_length=1, max_length=64)

    @field_validator("documents")
    @classmethod
    def unique_ids(cls, documents: list[PersistentDocument]) -> list[PersistentDocument]:
        if len({document.id for document in documents}) != len(documents):
            raise ValueError("Document identifiers must be unique")
        return documents


class MetadataFilter(BaseModel):
    model_config = ConfigDict(extra="forbid")
    department: str | None = Field(default=None, strict=True, min_length=1)
    category: str | None = Field(default=None, strict=True, min_length=1)

    @field_validator("department", "category")
    @classmethod
    def not_blank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("Filter values must not be blank")
        return value


class PersistentSearchInput(SearchInput):
    filters: MetadataFilter = Field(default_factory=MetadataFilter)
    exact: bool = Field(default=False, strict=True)
    document_id: str | None = Field(default=None, strict=True, min_length=1, max_length=128)
    document_ids: list[str] | None = Field(default=None, max_length=1000)

    @field_validator("document_ids")
    @classmethod
    def valid_document_ids(cls, value):
        if value is not None and any(
            not isinstance(item, str) or not item.strip() or len(item) > 128 for item in value
        ):
            raise ValueError("Document IDs must be nonblank strings of at most 128 characters")
        return value

    @field_validator("document_id")
    @classmethod
    def document_id_not_blank(cls, value):
        if value is not None and not value.strip():
            raise ValueError("Document ID must not be blank")
        return value
