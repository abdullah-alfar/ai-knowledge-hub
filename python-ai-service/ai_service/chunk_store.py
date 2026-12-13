"""Chunk persistence; shared collection compatibility checks come from Phase 4.3."""

from collections import Counter
from contextlib import closing, contextmanager
from hashlib import sha256
from uuid import NAMESPACE_URL, uuid5

import httpx
from qdrant_client import models

from ai_service.config import Settings
from ai_service.lexical_cache import invalidate, revision
from ai_service.processing import ChunkOptions, chunk_document
from ai_service.provider import OllamaEmbeddingProvider
from ai_service.qdrant_runtime import make_qdrant_client
from ai_service.qdrant_schemas import PersistentDocument
from ai_service.qdrant_store import QdrantDocumentService, VectorStoreError
from ai_service.search import prefixed_text


class QdrantChunkService(QdrantDocumentService):
    search_document_id_key = "document_id"

    def __init__(self, provider, client):
        super().__init__(provider, client)
        self.collection = self.settings.qdrant_chunk_collection

    def _manifest(self):
        return {**super()._manifest(), "kind": "document_chunks"}

    def _payload(self, record):
        payload = record.payload or {}
        if (
            payload.get("embedding_model") != self._probe.model
            or payload.get("dimensions") != self._probe.dimensions
            or not isinstance(payload.get("document_id"), str)
            or not isinstance(payload.get("chunk_id"), str)
            or not isinstance(payload.get("text"), str)
            or payload.get("content_hash") != sha256(payload.get("text", "").encode()).hexdigest()
        ):
            self._incompatible("invalid chunk payload")
        # The parent search serializer uses id; this alias is never written to storage.
        return {**payload, "id": payload["chunk_id"]}

    def _records(self, metrics, document_id=None):
        conditions = (
            models.Filter(
                must=[
                    models.FieldCondition(
                        key="document_id", match=models.MatchValue(value=document_id)
                    )
                ]
            )
            if document_id is not None
            else None
        )
        records, offset = [], None
        while True:
            batch, offset = self._call(
                metrics,
                self.client.scroll,
                scroll_filter=conditions,
                offset=offset,
                limit=256,
                with_payload=True,
                with_vectors=False,
            )
            for record in batch:
                self._payload(record)
            records.extend(batch)
            if offset is None:
                return records

    def lexical_payloads(self):
        """Rebuild once on restart/invalidation, without an Ollama dimension probe."""
        with self._lock:
            version = revision(self)
            if getattr(self, "_lexical_revision", None) != version:
                _, metrics = self._begin()
                if not self._call(metrics, self.client.collection_exists):
                    return []
                info = self._call(metrics, self.client.get_collection)
                manifest = (info.config.metadata or {}).get("ai_knowledge_hub", {})
                if manifest.get("kind") != "document_chunks":
                    self._incompatible("expected a document chunk collection")
                records, offset = [], None
                while True:
                    batch, offset = self._call(
                        metrics,
                        self.client.scroll,
                        offset=offset,
                        limit=256,
                        with_payload=True,
                        with_vectors=False,
                    )
                    for record in batch:
                        payload = record.payload or {}
                        if (
                            not isinstance(payload.get("document_id"), str)
                            or not isinstance(payload.get("chunk_id"), str)
                            or not isinstance(payload.get("text"), str)
                            or not isinstance(payload.get("metadata", {}), dict)
                            or payload.get("content_hash")
                            != sha256(payload.get("text", "").encode()).hexdigest()
                        ):
                            self._incompatible("invalid lexical chunk payload")
                        records.append(payload)
                    if offset is None:
                        break
                self._lexical_payloads = records
                self._lexical_revision = version
            return self._lexical_payloads

    def index_file(self, document, options: ChunkOptions, metadata=None):
        with self._lock:
            invalidate(self)
            try:
                return self._index_file(document, options, metadata)
            finally:
                invalidate(self)

    def _index_file(self, document, options: ChunkOptions, metadata=None):
        # Reuse the existing JSON metadata contract and ID validation.
        metadata = PersistentDocument(
            id=document.document_id,
            text="metadata validation",
            metadata=metadata if metadata is not None else {},
        ).metadata
        chunks = chunk_document(document, options, self.settings.max_document_chunks)
        texts = [prefixed_text(self.document_prefix, chunk.text) for chunk in chunks]
        with self._lock:
            start, metrics = self._begin()
            self._ensure(metrics)
            old = {
                str(record.id): record.payload
                for record in self._records(metrics, document.document_id)
            }
            occurrences = Counter()
            payloads, changed, reused = [], [], []
            for chunk, text in zip(chunks, texts, strict=True):
                digest = sha256(chunk.text.encode()).hexdigest()
                occurrence = occurrences[digest]
                occurrences[digest] += 1
                chunk_id = str(
                    uuid5(
                        NAMESPACE_URL,
                        f"ai-knowledge-hub/chunk/{document.document_id}/{digest}/{occurrence}",
                    )
                )
                payload = {
                    "document_id": document.document_id,
                    "chunk_id": chunk_id,
                    "chunk_index": chunk.chunk_index,
                    "total_chunks": len(chunks),
                    "filename": document.filename,
                    "file_type": document.file_type,
                    "text": chunk.text,
                    "content_hash": digest,
                    **options.model_dump(),
                    "embedding_model": self._probe.model,
                    "dimensions": self._probe.dimensions,
                    "metadata": metadata,
                    "start_char": chunk.start_char,
                    "end_char": chunk.end_char,
                }
                if chunk.page_number is not None:
                    payload["page_number"] = chunk.page_number
                payloads.append(payload)
                if chunk_id in old:
                    reused.append(payload)
                else:
                    changed.append((text, payload))
            # Complete every embedding batch before modifying existing points.
            points = []
            metrics["embedding_batches"] = []
            for offset in range(0, len(changed), 64):
                batch = changed[offset : offset + 64]
                result = self.provider.embed_batch([text for text, _ in batch])
                self._check_embedding(result)
                metrics["embedded_texts"] += len(batch)
                metrics["embedding_batches"].append(result.metrics.model_dump())
                points.extend(
                    models.PointStruct(id=p["chunk_id"], vector=v, payload=p)
                    for (_, p), v in zip(batch, result.vectors, strict=True)
                )
            for offset in range(0, len(points), 64):
                self._call(
                    metrics, self.client.upsert, points=points[offset : offset + 64], wait=True
                )
            for payload in reused:
                if old[payload["chunk_id"]] != payload:
                    self._call(
                        metrics,
                        self.client.overwrite_payload,
                        payload=payload,
                        points=[payload["chunk_id"]],
                        wait=True,
                    )
            obsolete = sorted(set(old) - {p["chunk_id"] for p in payloads})
            if obsolete:
                self._call(
                    metrics,
                    self.client.delete,
                    points_selector=models.PointIdsList(points=obsolete),
                    wait=True,
                )
            return self._finish(
                start,
                metrics,
                document_id=document.document_id,
                total_chunks=len(chunks),
                reused_embeddings=len(reused),
                removed_chunks=len(obsolete),
                dimensions=self._probe.dimensions,
                embedding_model=self._probe.model,
                warnings=document.warnings,
            )

    def search(self, body, query_embedding=None):
        # The inherited implementation sends vectors to Qdrant, which ranks all hits.
        result = super().search(body, query_embedding=query_embedding)
        result["indexed_chunks"] = result.pop("indexed_documents")
        for hit in result["results"]:
            hit["document_id"] = hit["payload"]["document_id"]
            hit["chunk_id"] = hit["payload"]["chunk_id"]
        return result

    def document_chunks(self, document_id):
        with self._lock:
            start, metrics = self._begin()
            self._ensure(metrics)
            chunks = [r.payload for r in self._records(metrics, document_id)]
            if not chunks:
                raise VectorStoreError("Document not found", 404)
            chunks.sort(key=lambda p: p["chunk_index"])
            return self._finish(
                start, metrics, document_id=document_id, total_chunks=len(chunks), chunks=chunks
            )

    def list_documents(self, limit=20, offset=0):
        if not 1 <= limit <= 64 or offset < 0:
            raise ValueError("Invalid pagination")
        with self._lock:
            start, metrics = self._begin()
            self._ensure(metrics)
            documents = {}
            for record in self._records(metrics):
                p = record.payload
                item = documents.setdefault(
                    p["document_id"],
                    {
                        "document_id": p["document_id"],
                        "filename": p["filename"],
                        "file_type": p["file_type"],
                        "metadata": p["metadata"],
                        "chunk_count": 0,
                    },
                )
                item["chunk_count"] += 1
            items = sorted(documents.values(), key=lambda p: p["document_id"])
            return self._finish(
                start,
                metrics,
                document_count=len(items),
                chunk_count=sum(p["chunk_count"] for p in items),
                documents=items[offset : offset + limit],
                next_offset=offset + limit if offset + limit < len(items) else None,
            )

    def delete(self, document_id):
        with self._lock:
            invalidate(self)
            try:
                return self._delete(document_id)
            finally:
                invalidate(self)

    def _delete(self, document_id):
        with self._lock:
            start, metrics = self._begin()
            self._ensure(metrics)
            records = self._records(metrics, document_id)
            if not records:
                raise VectorStoreError("Document not found", 404)
            self._call(
                metrics,
                self.client.delete,
                points_selector=models.FilterSelector(
                    filter=models.Filter(
                        must=[
                            models.FieldCondition(
                                key="document_id", match=models.MatchValue(value=document_id)
                            )
                        ]
                    )
                ),
                wait=True,
            )
            return self._finish(
                start, metrics, deleted_document=document_id, deleted_chunks=len(records)
            )


@contextmanager
def open_chunk_service(settings=None):
    settings = settings or Settings()
    with httpx.Client() as http, closing(make_qdrant_client(settings)) as client:
        yield QdrantChunkService(OllamaEmbeddingProvider(settings, http), client)
