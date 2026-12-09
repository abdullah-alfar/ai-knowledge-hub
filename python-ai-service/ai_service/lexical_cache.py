"""Process-local payload snapshot with a shared invalidation marker (no vectors)."""

from hashlib import sha256
from pathlib import Path
from uuid import uuid4


def marker(service):
    key = f"{service.settings.qdrant_url}/{service.collection}"
    # Isolate in-memory test clients. Native clients intentionally share the marker.
    if service.settings.app_environment == "test":
        key += f"/{id(service.client)}"
    directory = Path(service.settings.bm25_cache_directory)
    directory.mkdir(parents=True, exist_ok=True)
    return directory / sha256(key.encode()).hexdigest()


def invalidate(service):
    path = marker(service)
    temporary = path.with_suffix(f".{uuid4().hex}.tmp")
    temporary.write_text(uuid4().hex)
    temporary.replace(path)


def revision(service):
    path = marker(service)
    return path.read_text() if path.exists() else "initial"
