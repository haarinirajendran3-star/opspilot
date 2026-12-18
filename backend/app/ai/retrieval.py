"""Tenant-scoped lexical retrieval primitives for OpsPilot's RAG foundation.

The scorer is deliberately transparent and dependency-free. It is not represented
as embedding-based semantic search; an embedding backend can replace this interface.
"""
from __future__ import annotations

import math
import re
from collections import Counter

TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9_+.-]{1,}")
STOP_WORDS = {"the", "and", "for", "with", "from", "that", "this", "have", "has", "was", "were", "are", "you", "your", "into", "when", "then", "than", "not", "but", "can", "could", "should", "would", "our", "their", "they", "its", "after", "before", "during", "about", "over", "under"}


def tokens(text: str) -> list[str]:
    return [token for token in TOKEN_RE.findall(text.lower()) if token not in STOP_WORDS]


def lexical_rank(query: str, documents: list[dict], limit: int = 5) -> list[dict]:
    query_terms = tokens(query)
    if not query_terms:
        return []
    query_counts = Counter(query_terms)
    doc_terms = [Counter(tokens(f"{doc.get('title', '')} {doc.get('content', '')} {' '.join(doc.get('tags', []))}")) for doc in documents]
    n = max(len(documents), 1)
    document_frequency = Counter(term for counts in doc_terms for term in counts)
    ranked = []
    for doc, counts in zip(documents, doc_terms):
        length = max(sum(counts.values()), 1)
        score = 0.0
        matched = []
        for term, q_count in query_counts.items():
            frequency = counts.get(term, 0)
            if frequency:
                matched.append(term)
                inverse_frequency = math.log(1 + (n - document_frequency[term] + 0.5) / (document_frequency[term] + 0.5))
                denominator = frequency + 1.2 * (0.25 + 0.75 * length / 180.0)
                score += inverse_frequency * (frequency * 2.2 / denominator) * min(q_count, 2)
        if score > 0:
            # Exact phrase/title hits are useful tie-breakers, not proof of causality.
            title = str(doc.get("title", "")).lower()
            if query.lower().strip() in title:
                score *= 1.25
            ranked.append({**doc, "score": round(score, 4), "matched_terms": matched})
    return sorted(ranked, key=lambda item: (item["score"], item.get("id", 0)), reverse=True)[:limit]


def hybrid_rank(query: str, documents: list[dict], limit: int = 5, owner_id: int | None = None) -> tuple[list[dict], str, list[str]]:
    """Combine lexical and optional tenant-filtered Chroma semantic retrieval.

    The optional vector stack is loaded lazily; missing packages/model availability
    safely degrades to lexical ranking and is reported to callers.
    """
    lexical = lexical_rank(query, documents, max(limit * 3, limit))
    warnings: list[str] = []
    vector_scores: dict[int, float] = {}
    retrieval_mode = "lexical_fallback"
    if documents and owner_id is not None:
        try:
            from app.ai.vector_store import semantic_scores
            vector_scores = semantic_scores(query, documents, owner_id)
            if vector_scores:
                retrieval_mode = "hybrid_bm25_vector"
        except Exception as exc:  # optional model/runtime failures must not break incident analysis
            warnings.append(f"Semantic retrieval unavailable ({type(exc).__name__}); lexical ranking was used.")
    if retrieval_mode == "lexical_fallback":
        if not warnings:
            warnings.append("Semantic retrieval is not configured or returned no vectors; lexical ranking was used.")
        return lexical[:limit], retrieval_mode, warnings

    merged: dict[int, dict] = {}
    max_lexical = max((item["score"] for item in lexical), default=0.0) or 1.0
    for item in lexical:
        merged[item["id"]] = {**item, "lexical_score": item["score"], "vector_score": 0.0}
    for doc in documents:
        if doc["id"] in vector_scores:
            item = merged.setdefault(doc["id"], {**doc, "score": 0.0, "matched_terms": []})
            item["vector_score"] = vector_scores[doc["id"]]
    for item in merged.values():
        lexical_norm = item.get("lexical_score", 0.0) / max_lexical
        vector_norm = max(0.0, min(1.0, item.get("vector_score", 0.0)))
        item["score"] = round(0.45 * lexical_norm + 0.55 * vector_norm, 4)
    return sorted(merged.values(), key=lambda item: (item["score"], item["id"]), reverse=True)[:limit], retrieval_mode, warnings
