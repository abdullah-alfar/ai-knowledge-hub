"""Persistent retrieval: Ollama embeds; Qdrant stores, filters, and ranks."""

from hashlib import sha256
from threading import RLock
from time import perf_counter
from uuid import NAMESPACE_URL, uuid5

import httpx
from qdrant_client import QdrantClient, models
from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse

from ai_service.provider import OllamaEmbeddingProvider
from ai_service.qdrant_schemas import PersistentIndexInput, PersistentSearchInput
from ai_service.search import embedding_prefixes, prefixed_text


class VectorStoreError(Exception):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


def point_id(document_id: str) -> str:
    # Qdrant accepts UUIDs and unsigned integers, not arbitrary business identifiers.
    return str(uuid5(NAMESPACE_URL, f"ai-knowledge-hub/document/{document_id}"))


class QdrantDocumentService:
    search_document_id_key = "id"

    def __init__(self, provider: OllamaEmbeddingProvider, client: QdrantClient):
        self.provider = provider
        self.client = client
        self.settings = provider.settings
        self.collection = self.settings.qdrant_collection
        self.document_prefix, self.query_prefix = embedding_prefixes(self.settings)
        self._probe = None
        self._lock = RLock()

    def _begin(self):
        return perf_counter(), {
            "qdrant_ms": 0.0,
            "embedded_texts": 0,
            "embedding": None,
            "probe_embedded_texts": 0,
            "probe_embedding": None,
        }

    def _finish(self, start, metrics, **result):
        metrics["execution_ms"] = (perf_counter() - start) * 1000
        return {**result, "metrics": metrics}

    def _call(self, metrics, method, **kwargs):
        start = perf_counter()
        try:
            return method(collection_name=self.collection, **kwargs)
        except UnexpectedResponse as exc:
            raise VectorStoreError(f"Qdrant returned HTTP {exc.status_code}") from exc
        except (ResponseHandlingException, httpx.RequestError) as exc:
            source = getattr(exc, "source", exc)
            if isinstance(source, httpx.TimeoutException):
                raise VectorStoreError("Qdrant request timed out", 504) from exc
            raise VectorStoreError("Cannot connect to Qdrant", 503) from exc
        finally:
            metrics["qdrant_ms"] += (perf_counter() - start) * 1000

    def _incompatible(self, reason):
        raise VectorStoreError(
            f"Incompatible Qdrant collection: {reason}. Use a different collection name; "
            "the existing collection has not been recreated or deleted.",
            409,
        )

    def _manifest(self):
        return {
            "schema_version": 1,
            "requested_model": self.settings.embedding_model,
            "embedding_model": self._probe.model,
            "dimensions": self._probe.dimensions,
            "document_prefix": self.document_prefix,
            "query_prefix": self.query_prefix,
        }

    def _ensure(self, metrics):
        exists = self._call(metrics, self.client.collection_exists)
        info = self._call(metrics, self.client.get_collection) if exists else None
        if info is not None:
            manifest = (info.config.metadata or {}).get("ai_knowledge_hub")
            if not isinstance(manifest, dict):
                self._incompatible("missing embedding-model metadata")
            for key, expected in {
                "schema_version": 1,
                "requested_model": self.settings.embedding_model,
                "document_prefix": self.document_prefix,
                "query_prefix": self.query_prefix,
            }.items():
                if manifest.get(key) != expected:
                    self._incompatible(f"{key} does not match configured settings")
        # A real probe detects model dimensions even before the first document is indexed.
        # It is cached only in this Python service and reported separately from query/doc calls.
        if self._probe is None:
            self._probe = self.provider.embed(
                prefixed_text(self.document_prefix, "Embedding dimension compatibility check.")
            )
            metrics["probe_embedding"] = self._probe.metrics.model_dump()
            metrics["probe_embedded_texts"] = 1
        if not exists:
            try:
                self._call(
                    metrics,
                    self.client.create_collection,
                    vectors_config=models.VectorParams(
                        size=self._probe.dimensions, distance=models.Distance.COSINE
                    ),
                    metadata={"ai_knowledge_hub": self._manifest()},
                )
            except VectorStoreError as exc:
                # Another process may have created it. Validate it rather than overwriting it.
                if not self._call(metrics, self.client.collection_exists):
                    raise exc
            info = self._call(metrics, self.client.get_collection)
        vectors = info.config.params.vectors
        if not isinstance(vectors, models.VectorParams):
            self._incompatible("expected one unnamed vector")
        if vectors.size != self._probe.dimensions:
            self._incompatible(f"vector dimensions {vectors.size} != {self._probe.dimensions}")
        if vectors.distance != models.Distance.COSINE:
            self._incompatible("distance must be Cosine")
        if (info.config.metadata or {}).get("ai_knowledge_hub") != self._manifest():
            self._incompatible("embedding model, dimensions, or prefixes differ")
        return info

    def _check_embedding(self, result):
        if result.model != self._probe.model or result.dimensions != self._probe.dimensions:
            self._incompatible("Ollama returned a different embedding model or dimension")

    def _payload(self, record):
        payload = record.payload or {}
        if (
            payload.get("embedding_model") != self._probe.model
            or payload.get("dimensions") != self._probe.dimensions
            or not isinstance(payload.get("id"), str)
            or not isinstance(payload.get("text"), str)
            or payload.get("content_hash") != sha256(payload.get("text", "").encode()).hexdigest()
        ):
            self._incompatible("document payload has incompatible or invalid embedding metadata")
        return payload

    def collection_info(self):
        with self._lock:
            start, metrics = self._begin()
            info = self._ensure(metrics)
            count = self._call(metrics, self.client.count, exact=True).count
            return self._finish(
                start,
                metrics,
                collection=self.collection,
                status=info.status,
                count=count,
                distance="Cosine",
                **self._manifest(),
            )

    def index(self, documents, *, require_existing=False):
        body = PersistentIndexInput(documents=documents)
        # Validate all prefixed inputs before modifying any points.
        texts = [prefixed_text(self.document_prefix, doc.text) for doc in body.documents]
        with self._lock:
            start, metrics = self._begin()
            self._ensure(metrics)
            records = self._call(
                metrics,
                self.client.retrieve,
                ids=[point_id(doc.id) for doc in body.documents],
                with_payload=True,
                with_vectors=False,
            )
            existing = {record.id: self._payload(record) for record in records}
            if require_existing and any(point_id(doc.id) not in existing for doc in body.documents):
                raise VectorStoreError("Document not found", 404)
            changed, reused, metadata_updates, payloads = [], 0, [], []
            for doc, text in zip(body.documents, texts, strict=True):
                payload = {
                    **doc.model_dump(),
                    "content_hash": sha256(doc.text.encode()).hexdigest(),
                    "embedding_model": self._probe.model,
                    "dimensions": self._probe.dimensions,
                }
                payloads.append(payload)
                old = existing.get(point_id(doc.id))
                if old and old["content_hash"] == payload["content_hash"]:
                    reused += 1
                    if old != payload:
                        metadata_updates.append((doc.id, payload))
                else:
                    changed.append((doc.id, text, payload))
            if changed:
                result = self.provider.embed_batch([text for _, text, _ in changed])
                self._check_embedding(result)
                metrics["embedded_texts"] = len(changed)
                metrics["embedding"] = result.metrics.model_dump()
                points = [
                    models.PointStruct(id=point_id(doc_id), vector=vector, payload=payload)
                    for (doc_id, _, payload), vector in zip(changed, result.vectors, strict=True)
                ]
                self._call(metrics, self.client.upsert, points=points, wait=True)
            for doc_id, payload in metadata_updates:
                self._call(
                    metrics,
                    self.client.overwrite_payload,
                    payload=payload,
                    points=[point_id(doc_id)],
                    wait=True,
                )
            return self._finish(
                start,
                metrics,
                collection=self.collection,
                indexed_documents=len(body.documents),
                reused_embeddings=reused,
                metadata_updates=len(metadata_updates),
                documents=payloads,
            )

    def get(self, document_id):
        with self._lock:
            start, metrics = self._begin()
            self._ensure(metrics)
            records = self._call(
                metrics,
                self.client.retrieve,
                ids=[point_id(document_id)],
                with_payload=True,
                with_vectors=False,
            )
            if not records:
                raise VectorStoreError("Document not found", 404)
            return self._finish(start, metrics, document=self._payload(records[0]))

    def list_documents(self, limit=20, offset=None):
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 64:
            raise ValueError("limit must be an integer between 1 and 64")
        with self._lock:
            start, metrics = self._begin()
            self._ensure(metrics)
            records, next_offset = self._call(
                metrics,
                self.client.scroll,
                limit=limit,
                offset=offset,
                with_payload=True,
                with_vectors=False,
            )
            return self._finish(
                start,
                metrics,
                documents=[self._payload(record) for record in records],
                next_offset=str(next_offset) if next_offset is not None else None,
            )

    def delete(self, document_id):
        with self._lock:
            start, metrics = self._begin()
            self._ensure(metrics)
            records = self._call(
                metrics,
                self.client.retrieve,
                ids=[point_id(document_id)],
                with_payload=True,
                with_vectors=False,
            )
            if not records:
                raise VectorStoreError("Document not found", 404)
            self._payload(records[0])
            self._call(
                metrics,
                self.client.delete,
                points_selector=models.PointIdsList(points=[point_id(document_id)]),
                wait=True,
            )
            return self._finish(start, metrics, deleted_document=document_id)

    def search(self, body: PersistentSearchInput, query_embedding=None):
        body = PersistentSearchInput.model_validate(body)
        query_text = prefixed_text(self.query_prefix, body.query)
        with self._lock:
            start, metrics = self._begin()
            self._ensure(metrics)
            top_k = body.top_k if body.top_k is not None else self.settings.search_top_k
            threshold = (
                body.min_similarity
                if body.min_similarity is not None
                else self.settings.search_min_similarity
            )
            count = self._call(metrics, self.client.count, exact=True).count
            hits = []
            if count and body.document_ids != []:
                result = query_embedding or self.provider.embed(query_text)
                self._check_embedding(result)
                metrics["embedded_texts"] = 0 if query_embedding is not None else 1
                metrics["embedding"] = (
                    None if query_embedding is not None else result.metrics.model_dump()
                )
                conditions = [
                    models.FieldCondition(
                        key=f"metadata.{key}", match=models.MatchValue(value=value)
                    )
                    for key, value in body.filters.model_dump(exclude_none=True).items()
                ]
                if body.document_id is not None:
                    conditions.append(
                        models.FieldCondition(
                            key=self.search_document_id_key,
                            match=models.MatchValue(value=body.document_id),
                        )
                    )
                if body.document_ids is not None:
                    conditions.append(
                        models.FieldCondition(
                            key=self.search_document_id_key,
                            match=models.MatchAny(any=body.document_ids),
                        )
                    )
                response = self._call(
                    metrics,
                    self.client.query_points,
                    query=result.vector,
                    query_filter=models.Filter(must=conditions) if conditions else None,
                    limit=top_k,
                    score_threshold=threshold,
                    search_params=models.SearchParams(exact=body.exact),
                    with_payload=True,
                    with_vectors=False,
                )
                for rank, point in enumerate(response.points, 1):
                    payload = self._payload(point)
                    hits.append(
                        {
                            "id": payload["id"],
                            "text": payload["text"],
                            "payload": payload,
                            "similarity": point.score,
                            "rank": rank,
                        }
                    )
            return self._finish(
                start,
                metrics,
                query=body.query,
                model=self._probe.model,
                dimensions=self._probe.dimensions,
                indexed_documents=count,
                top_k=top_k,
                min_similarity=threshold,
                exact=body.exact,
                results=hits,
            )
