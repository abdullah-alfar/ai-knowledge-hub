"""Optional lazy CPU cross-encoder. Raw logits, never probabilities or embeddings."""

import math
from threading import RLock
from time import perf_counter

from ai_service.qdrant_store import VectorStoreError


class CpuReranker:
    def __init__(self, settings):
        self.settings = settings
        self.model = None
        self.lock = RLock()

    def rank(self, question, candidates):
        with self.lock:
            return self._rank(question, candidates)

    def _rank(self, question, candidates):
        settings = self.settings
        load_ms = None
        if self.model is None:
            start = perf_counter()
            try:
                import torch
                from sentence_transformers import CrossEncoder

                torch.set_num_threads(settings.reranker_threads)
                self.model = CrossEncoder(
                    settings.reranker_model,
                    revision=settings.reranker_revision,
                    device="cpu",
                    max_length=512,
                    activation_fn=torch.nn.Identity(),
                    cache_folder=settings.reranker_cache_directory,
                    local_files_only=settings.reranker_local_files_only,
                    trust_remote_code=False,
                )
                if self.model.model.config.num_labels != 1:
                    self.model = None
                    raise ValueError("Reranker must return one scalar per pair")
            except Exception as exc:
                raise VectorStoreError(
                    "Reranking model unavailable. Install the reranking extra and cache "
                    "the configured model/revision.",
                    503,
                ) from exc
            load_ms = (perf_counter() - start) * 1000
        start = perf_counter()
        try:
            scores = self.model.predict(
                [(question, hit["payload"]["text"]) for hit in candidates],
                batch_size=settings.reranker_batch_size,
                show_progress_bar=False,
            )
            scores = [float(score) for score in scores]
            if len(scores) != len(candidates) or not all(math.isfinite(s) for s in scores):
                raise ValueError("Invalid reranker scores")
        except Exception as exc:
            raise VectorStoreError(
                "Cross-encoder inference failed; no fallback was substituted.", 502
            ) from exc
        ranked = [
            {**hit, "reranker_score": score} for hit, score in zip(candidates, scores, strict=True)
        ]
        ranked.sort(key=lambda hit: (-hit["reranker_score"], hit["chunk_id"]))
        return (
            [{**hit, "reranker_rank": rank} for rank, hit in enumerate(ranked, 1)],
            {"rerank_ms": (perf_counter() - start) * 1000, "reranker_load_ms": load_ms},
        )
