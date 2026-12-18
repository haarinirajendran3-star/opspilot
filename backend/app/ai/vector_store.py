"""Optional Sentence Transformers + Chroma semantic index, isolated by owner."""
from __future__ import annotations

from functools import lru_cache

from app.core.config import settings


@lru_cache(maxsize=1)
def _encoder():
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(settings.embedding_model)


@lru_cache(maxsize=1)
def _collection():
    import chromadb
    client = chromadb.PersistentClient(path=settings.vector_db_path)
    return client.get_or_create_collection(
        name="opspilot_knowledge_v1", metadata={"hnsw:space": "cosine"}
    )


def semantic_scores(query: str, documents: list[dict], owner_id: int) -> dict[int, float]:
    """Upsert the caller's current documents then query only that owner's records."""
    if not documents:
        return {}
    encoder = _encoder()
    collection = _collection()
    texts = [f"{doc.get('title', '')}\n{doc.get('content', '')}\n{' '.join(doc.get('tags', []))}" for doc in documents]
    ids = [f"owner-{owner_id}-doc-{doc['id']}" for doc in documents]
    vectors = encoder.encode(texts, normalize_embeddings=True).tolist()
    collection.upsert(ids=ids, documents=texts, embeddings=vectors,
                      metadatas=[{"owner_id": owner_id, "document_id": doc["id"]} for doc in documents])
    query_vector = encoder.encode([query], normalize_embeddings=True).tolist()[0]
    result = collection.query(query_embeddings=[query_vector], n_results=min(len(documents), 20),
                              where={"owner_id": owner_id}, include=["metadatas", "distances"])
    scores: dict[int, float] = {}
    for metadata, distance in zip(result.get("metadatas", [[]])[0], result.get("distances", [[]])[0]):
        # Chroma cosine distance is 1 - cosine similarity. Clamp to a relevance range.
        scores[int(metadata["document_id"])] = max(0.0, min(1.0, 1.0 - float(distance)))
    return scores
