#!/usr/bin/env python3
"""Arithmetic teaching fixture, not live model scores. No Qdrant/Ollama needed."""

import json

from ai_service.retrieval import reciprocal_rank_fusion

if __name__ == "__main__":
    # These IDs represent two illustrative ranked lists, not fabricated AI outputs.
    semantic = [{"chunk_id": key} for key in ["hr", "database", "it"]]
    keyword = [{"chunk_id": key} for key in ["database", "it", "other"]]
    print("Teaching ranks: semantic=[hr,database,it], BM25=[database,it,other]")
    print("database: 1/(60+2) + 1/(60+1)")
    print(json.dumps(reciprocal_rank_fusion([semantic, keyword]), indent=2))
