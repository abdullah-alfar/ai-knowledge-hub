"""Extract text, then split it using character offsets. No model calls here."""

import re
from bisect import bisect_right
from io import BytesIO
from pathlib import Path
from typing import Literal
from zipfile import ZipFile

from docx import Document as DocxDocument
from docx.table import Table
from pydantic import BaseModel, ConfigDict, Field, model_validator
from pypdf import PdfReader


class ProcessingError(Exception):
    def __init__(self, message: str, status_code: int = 422):
        super().__init__(message)
        self.status_code = status_code


class ChunkOptions(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    chunk_size: int = Field(default=1000, ge=1, le=30000)
    chunk_overlap: int = Field(default=100, ge=0)
    chunking_strategy: Literal["fixed", "recursive", "paragraph"] = "recursive"

    @model_validator(mode="after")
    def valid_overlap(self):
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("chunk_overlap must be smaller than chunk_size (characters)")
        return self


class SourcePage(BaseModel):
    text: str
    page_number: int | None = None


class ExtractedDocument(BaseModel):
    document_id: str
    filename: str
    file_type: str
    pages: list[SourcePage]
    warnings: list[str] = Field(default_factory=list)


class Chunk(BaseModel):
    chunk_index: int
    text: str
    page_number: int | None
    start_char: int
    end_char: int


def safe_filename(filename: str) -> str:
    name = Path(filename.replace("\\", "/")).name
    name = "".join(char for char in name if char.isprintable()).strip()
    if not name or len(name) > 255:
        raise ProcessingError("Filename must contain 1–255 printable characters")
    return name


def extract_document(data: bytes, filename: str, document_id: str, settings):
    filename = safe_filename(filename)
    if not isinstance(document_id, str) or not document_id.strip() or len(document_id) > 128:
        raise ProcessingError("Document ID must contain 1–128 nonblank characters")
    if len(data) > settings.max_upload_bytes:
        raise ProcessingError("File exceeds MAX_UPLOAD_BYTES", 413)
    kind = Path(filename).suffix.lower().lstrip(".")
    if kind not in {"pdf", "docx", "txt", "md", "markdown"}:
        raise ProcessingError("Supported formats: PDF, DOCX, TXT, MD, Markdown", 415)
    if not data:
        raise ProcessingError("Document is empty")
    warnings = []
    try:
        if kind == "pdf":
            reader = PdfReader(BytesIO(data))
            if reader.is_encrypted:
                raise ProcessingError("Encrypted PDFs are not supported")
            pages = []
            total = 0
            for number, page in enumerate(reader.pages, 1):
                text = page.extract_text() or ""
                total += len(text)
                if total > settings.max_extracted_characters:
                    raise ProcessingError("Extracted text exceeds MAX_EXTRACTED_CHARACTERS", 413)
                pages.append(SourcePage(text=text, page_number=number))
                if not text.strip():
                    warnings.append(f"Page {number} has no extractable text; no OCR performed")
        elif kind == "docx":
            with ZipFile(BytesIO(data)) as archive:
                if sum(item.file_size for item in archive.infolist()) > 50_000_000:
                    raise ProcessingError("DOCX expanded size exceeds 50 MB", 413)
            document = DocxDocument(BytesIO(data))
            parts = []
            for block in document.iter_inner_content():
                if isinstance(block, Table):
                    parts.extend("\t".join(cell.text for cell in row.cells) for row in block.rows)
                else:
                    parts.append(block.text)
            pages = [SourcePage(text="\n\n".join(parts))]
        else:
            text = data.decode("utf-8-sig")
            if "\x00" in text:
                raise ProcessingError("Text files must contain UTF-8 text, not binary data")
            pages = [SourcePage(text=text)]
    except ProcessingError:
        raise
    except Exception as exc:
        # Parser details may expose file content. Keep the public error explicit and bounded.
        raise ProcessingError(f"Cannot extract {kind.upper()}: corrupted or invalid file") from exc
    if sum(len(page.text) for page in pages) > settings.max_extracted_characters:
        raise ProcessingError("Extracted text exceeds MAX_EXTRACTED_CHARACTERS", 413)
    if not any(page.text.strip() for page in pages):
        if kind == "pdf":
            raise ProcessingError(
                "PDF has no extractable text (scanned or blank); OCR is not supported"
            )
        raise ProcessingError("Document contains no extractable text")
    return ExtractedDocument(
        document_id=document_id, filename=filename, file_type=kind, pages=pages, warnings=warnings
    )


def chunk_document(document: ExtractedDocument, options: ChunkOptions, max_chunks=2000):
    """Offsets and sizes count Unicode characters, including whitespace, per source page.

    Prefer paragraph, then sentence, then whitespace boundaries for recursive mode.
    Paragraph mode prefers blank lines only. Oversized units fall back to fixed windows.
    Overlap is an exact character suffix; chunks never cross PDF pages.
    """
    options = ChunkOptions.model_validate(options)
    chunks = []
    patterns = [r"\n\s*\n"]
    if options.chunking_strategy == "recursive":
        patterns += [r"[.!?](?:\s+|$)", r"\s+"]
    for page in document.pages:
        text = page.text
        boundaries = [[match.end() for match in re.finditer(p, text)] for p in patterns]
        start = 0
        while start < len(text):
            end = min(start + options.chunk_size, len(text))
            if end < len(text) and options.chunking_strategy != "fixed":
                # Leave enough new characters to guarantee forward progress with overlap.
                for candidates in boundaries:
                    position = bisect_right(candidates, end) - 1
                    if position >= 0 and candidates[position] > start + options.chunk_overlap:
                        end = candidates[position]
                        break
            if text[start:end].strip():
                chunks.append(
                    Chunk(
                        chunk_index=len(chunks),
                        text=text[start:end],
                        page_number=page.page_number,
                        start_char=start,
                        end_char=end,
                    )
                )
                if len(chunks) > max_chunks:
                    raise ProcessingError("Document exceeds MAX_DOCUMENT_CHUNKS", 413)
            if end == len(text):
                break
            start = end - options.chunk_overlap
    return chunks
