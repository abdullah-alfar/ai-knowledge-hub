"""Resource ownership shared by standalone examples and the API."""

from contextlib import closing, contextmanager

import httpx
from qdrant_client import QdrantClient

from ai_service.config import Settings
from ai_service.provider import OllamaEmbeddingProvider
from ai_service.qdrant_store import QdrantDocumentService


def make_qdrant_client(settings: Settings) -> QdrantClient:
    api_key = settings.qdrant_api_key.get_secret_value() if settings.qdrant_api_key else None
    return QdrantClient(
        url=str(settings.qdrant_url).rstrip("/"),
        api_key=api_key or None,
        timeout=settings.qdrant_timeout_seconds,
        # No eager network request: Phase 4.1/4.2 still work when Qdrant is offline.
        check_compatibility=False,
    )


@contextmanager
def open_qdrant_service(settings: Settings | None = None):
    settings = settings or Settings()
    with httpx.Client() as http_client, closing(make_qdrant_client(settings)) as qdrant:
        yield QdrantDocumentService(OllamaEmbeddingProvider(settings, http_client), qdrant)
