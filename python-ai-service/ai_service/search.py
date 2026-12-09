"""Small process-local index: no database, retrieval framework, or model-generated scores."""

from dataclasses import dataclass
from threading import RLock
from time import perf_counter

from ai_service.provider import OllamaEmbeddingProvider, ProviderError
from ai_service.search_schemas import (
    CompareInput,
    Comparison,
    Document,
    IndexInput,
    IndexListing,
    IndexResult,
    OperationMetrics,
    SearchHit,
    SearchInput,
    SearchResult,
)
from ai_service.similarity import cosine_similarity


class SearchInputError(ValueError):
    pass


def prefixed_text(prefix: str, text: str) -> str:
    value = prefix + text
    if len(value) > 32_000:
        raise SearchInputError("Text including its model prefix exceeds 32,000 characters")
    return value


def embedding_prefixes(settings):
    nomic = settings.embedding_model.split(":")[0] == "nomic-embed-text"
    document = settings.search_document_prefix
    query = settings.search_query_prefix
    return (
        document if document is not None else ("search_document: " if nomic else ""),
        query if query is not None else ("search_query: " if nomic else ""),
    )


@dataclass(frozen=True)
class IndexedDocument:
    document: Document
    vector: tuple[float, ...]


class SemanticSearchService:
    def __init__(self, provider: OllamaEmbeddingProvider):
        self.provider = provider
        self.document_prefix, self.query_prefix = embedding_prefixes(provider.settings)
        self._documents: dict[str, IndexedDocument] = {}
        self._model: str | None = None
        self._dimensions: int | None = None
        # Serialize index/search/clear operations for a consistent snapshot.
        # Holding this during inference is intentional for this small learning app.
        self._lock = RLock()

    def compare(self, text_a: str, text_b: str) -> Comparison:
        body = CompareInput(text_a=text_a, text_b=text_b)
        start = perf_counter()
        # Symmetric text comparison: use the same document role for both texts.
        result = self.provider.embed_batch(
            [
                prefixed_text(self.document_prefix, body.text_a),
                prefixed_text(self.document_prefix, body.text_b),
            ]
        )
        similarity_start = perf_counter()
        score = cosine_similarity(*result.vectors)
        similarity_ms = (perf_counter() - similarity_start) * 1000
        return Comparison(
            model=result.model,
            dimensions=result.dimensions,
            similarity=score,
            metrics=OperationMetrics(
                execution_ms=(perf_counter() - start) * 1000,
                similarity_ms=similarity_ms,
                embedded_texts=2,
                embedding=result.metrics,
            ),
        )

    def index(self, documents: list[Document]) -> IndexResult:
        body = IndexInput(documents=documents)
        start = perf_counter()
        with self._lock:
            changed = [
                document
                for document in body.documents
                if document.id not in self._documents
                or self._documents[document.id].document != document
            ]
            new_entries = {}
            embedding = None
            model, dimensions = self._model, self._dimensions
            if changed:
                result = self.provider.embed_batch(
                    [prefixed_text(self.document_prefix, document.text) for document in changed]
                )
                # A changed provider model cannot be mixed with reused vectors.
                if len(changed) != len(body.documents):
                    self._check_space(result.model, result.dimensions)
                model, dimensions, embedding = result.model, result.dimensions, result.metrics
                for document, vector in zip(changed, result.vectors, strict=True):
                    new_entries[document.id] = IndexedDocument(document, tuple(vector))
            replacement = {
                document.id: new_entries[document.id]
                if document.id in new_entries
                else self._documents[document.id]
                for document in body.documents
            }
            # Commit only after successful embedding and validation; failures keep the old index.
            self._documents = replacement
            self._model, self._dimensions = model, dimensions
            return IndexResult(
                **self.list_documents().model_dump(),
                reused_documents=len(body.documents) - len(changed),
                metrics=OperationMetrics(
                    execution_ms=(perf_counter() - start) * 1000,
                    similarity_ms=None,
                    embedded_texts=len(changed),
                    embedding=embedding,
                ),
            )

    def _check_space(self, model: str, dimensions: int):
        if model != self._model or dimensions != self._dimensions:
            raise ProviderError(
                "Embedding model or dimensions changed; clear and rebuild the index"
            )

    def search(
        self, query: str, top_k: int | None = None, min_similarity: float | None = None
    ) -> SearchResult:
        body = SearchInput(query=query, top_k=top_k, min_similarity=min_similarity)
        top_k = body.top_k if body.top_k is not None else self.provider.settings.search_top_k
        threshold = body.min_similarity
        if threshold is None:
            threshold = self.provider.settings.search_min_similarity
        start = perf_counter()
        with self._lock:
            hits = []
            embedding = None
            similarity_ms = None
            if self._documents:
                result = self.provider.embed(prefixed_text(self.query_prefix, body.query))
                self._check_space(result.model, result.dimensions)
                embedding = result.metrics
                similarity_start = perf_counter()
                for entry in self._documents.values():
                    score = cosine_similarity(result.vector, entry.vector)
                    if score >= threshold:
                        hits.append(
                            SearchHit(**entry.document.model_dump(), similarity=score, rank=0)
                        )
                # Insertion order breaks exact ties predictably.
                hits.sort(key=lambda hit: hit.similarity, reverse=True)
                hits = hits[:top_k]
                for rank, hit in enumerate(hits, start=1):
                    hits[rank - 1] = hit.model_copy(update={"rank": rank})
                similarity_ms = (perf_counter() - similarity_start) * 1000
            return SearchResult(
                query=body.query,
                model=self._model,
                dimensions=self._dimensions,
                indexed_documents=len(self._documents),
                top_k=top_k,
                min_similarity=threshold,
                results=hits,
                metrics=OperationMetrics(
                    execution_ms=(perf_counter() - start) * 1000,
                    similarity_ms=similarity_ms,
                    embedded_texts=1 if embedding is not None else 0,
                    embedding=embedding,
                ),
            )

    def list_documents(self) -> IndexListing:
        with self._lock:
            return IndexListing(
                model=self._model,
                dimensions=self._dimensions,
                count=len(self._documents),
                documents=[entry.document for entry in self._documents.values()],
            )

    def clear(self) -> int:
        with self._lock:
            count = len(self._documents)
            self._documents.clear()
            self._model = self._dimensions = None
            return count
