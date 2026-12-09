#!/usr/bin/env python3
"""Real Phase 4.6 workflow. Requires running Laravel/Python/native AI services.

Creates two uniquely named learning accounts and a conversation; uploads then
removes only its own PDF. Retains MariaDB conversation/source history as evidence.
No tokens, passwords or service keys are written to the report.
Run: uv run python scripts/verify_laravel.py --laravel-url http://127.0.0.1:8002
"""

import argparse
import json
import secrets
import subprocess
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import httpx
from qdrant_client import QdrantClient, models
from verify_rag import snapshot

from ai_service.config import Settings

ROOT = Path(__file__).resolve().parents[2]


def worker():
    result = subprocess.run(
        [
            "php",
            "artisan",
            "queue:work",
            "database",
            "--stop-when-empty",
            "--sleep=1",
            "--timeout=900",
        ],
        cwd=ROOT / "laravel-backend",
        capture_output=True,
        text=True,
        timeout=1000,
    )
    if result.returncode:
        raise RuntimeError("Queue worker failed; inspect the local Laravel log.")
    return result.stdout.strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--laravel-url", default="http://127.0.0.1:8002")
    args = parser.parse_args()
    settings = Settings()
    output = {"executed_at_utc": datetime.now(UTC).isoformat()}
    destination = ROOT / "docs/phase-4.6-verification.json"

    def save():
        destination.write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n")

    with (
        httpx.Client(base_url=args.laravel_url, timeout=300) as http,
        closing(QdrantClient(url=str(settings.qdrant_url))) as qdrant,
    ):
        output["collections_before"] = snapshot(qdrant)
        output["python_missing_key_status"] = httpx.post(
            "http://127.0.0.1:8001/rag/ask", json={"question": "test"}
        ).status_code
        assert output["python_missing_key_status"] == 401
        tokens = []
        users = []
        suffix = uuid4().hex[:12]
        for label in ("owner", "other"):
            password = secrets.token_urlsafe(24)
            response = http.post(
                "/api/register",
                json={
                    "name": f"Phase 4.6 {label}",
                    "email": f"{label}-{suffix}@example.test",
                    "password": password,
                    "password_confirmation": password,
                },
            )
            response.raise_for_status()
            users.append(response.json()["user"]["id"])
            tokens.append({"Authorization": "Bearer " + response.json()["token"]})
        owner, other = tokens
        output["user_ids"] = users
        path = ROOT / "python-ai-service/examples/samples/policies.pdf"
        with path.open("rb") as stream:
            response = http.post(
                "/api/documents",
                headers=owner,
                files={"file": (path.name, stream, "application/pdf")},
            )
        response.raise_for_status()
        doc = response.json()["data"]
        doc_id = doc["id"]
        output["uploaded_document"] = doc
        save()
        output["index_worker"] = worker()
        response = http.get(f"/api/documents/{doc_id}", headers=owner)
        response.raise_for_status()
        output["indexed_document"] = response.json()["data"]
        assert output["indexed_document"]["status"] == "indexed", response.text
        condition = models.Filter(
            must=[models.FieldCondition(key="document_id", match=models.MatchValue(value=doc_id))]
        )
        chunks, _ = qdrant.scroll(
            settings.qdrant_chunk_collection,
            scroll_filter=condition,
            limit=100,
            with_payload=True,
            with_vectors=True,
        )
        output["qdrant_chunks"] = [
            {"id": str(p.id), "dimensions": len(p.vector), "payload": p.payload} for p in chunks
        ]
        assert len(chunks) == output["indexed_document"]["total_chunks"] > 0
        conversation = http.post(
            "/api/conversations", headers=owner, json={"title": "Phase 4.6 real PDF verification"}
        )
        conversation.raise_for_status()
        conversation_id = conversation.json()["data"]["id"]
        output["conversation_id"] = conversation_id
        question = {"question": "How many vacation days do employees receive?"}
        preview = http.post(
            f"/api/conversations/{conversation_id}/preview", headers=owner, json=question
        )
        preview.raise_for_status()
        output["preview"] = preview.json()
        answer = http.post(
            f"/api/conversations/{conversation_id}/ask", headers=owner, json=question
        )
        answer.raise_for_status()
        output["answer"] = answer.json()["data"]
        save()
        assert output["answer"]["status"] == "answered", answer.text
        assert output["answer"]["sources"]
        assert {s["document_id"] for s in output["answer"]["sources"]} == {doc_id}
        checks = {}
        for label, method, endpoint in [
            ("view", "GET", f"/api/documents/{doc_id}"),
            ("download", "GET", f"/api/documents/{doc_id}/download"),
            ("retry", "POST", f"/api/documents/{doc_id}/retry"),
            ("delete", "DELETE", f"/api/documents/{doc_id}"),
            ("history", "GET", f"/api/conversations/{conversation_id}/messages"),
        ]:
            checks[label] = http.request(method, endpoint, headers=other).status_code
            assert checks[label] == 403
        checks["listed_documents"] = len(http.get("/api/documents", headers=other).json()["data"])
        other_conversation = http.post(
            "/api/conversations", headers=other, json={"title": "Empty authorized documents"}
        ).json()["data"]["id"]
        empty = http.post(
            f"/api/conversations/{other_conversation}/ask", headers=other, json=question
        )
        empty.raise_for_status()
        checks["other_user_answer"] = empty.json()["data"]
        assert checks["other_user_answer"]["status"] == "insufficient_context"
        assert checks["other_user_answer"]["metrics"] is None
        output["isolation"] = checks
        deletion = http.delete(f"/api/documents/{doc_id}", headers=owner)
        deletion.raise_for_status()
        output["delete_requested"] = deletion.json()["data"]["status"]
        output["delete_worker"] = worker()
        output["document_after_delete_status"] = http.get(
            f"/api/documents/{doc_id}", headers=owner
        ).status_code
        output["remaining_document_chunks"] = qdrant.count(
            settings.qdrant_chunk_collection, count_filter=condition, exact=True
        ).count
        assert output["document_after_delete_status"] == 404
        assert output["remaining_document_chunks"] == 0
        history = http.get(f"/api/conversations/{conversation_id}/messages", headers=owner)
        history.raise_for_status()
        output["history_after_document_delete"] = history.json()["data"]
        assert len(output["history_after_document_delete"]) == 2
        assert output["history_after_document_delete"][1]["sources"]
        output["collections_after"] = snapshot(qdrant)
        output["collections_unchanged"] = (
            output["collections_before"] == output["collections_after"]
        )
        assert output["collections_unchanged"]
        # Revoke just the two verification tokens; retain source history.
        for headers in tokens:
            http.post("/api/logout", headers=headers).raise_for_status()
        save()
        print(
            json.dumps(
                {
                    "status": "verified",
                    "document_id": doc_id,
                    "conversation_id": conversation_id,
                    "chunks": len(chunks),
                    "answer": output["answer"],
                    "collections_unchanged": True,
                },
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
