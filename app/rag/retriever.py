"""Semantic policy retriever backed by PostgreSQL pgvector cosine search."""

from functools import lru_cache
from typing import Any

from sentence_transformers import SentenceTransformer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import PolicyChunk

EMBED_MODEL_NAME = "all-MiniLM-L6-v2"


@lru_cache
def _get_embedder() -> SentenceTransformer:
    """Load the embedding model ONCE and reuse it across requests."""
    return SentenceTransformer(EMBED_MODEL_NAME)


def search_policies(
    db: Session,
    query: str,
    top_k: int = 4,
) -> list[dict[str, Any]]:
    """Find the top_k policy chunks most similar in meaning to query."""
    model = _get_embedder()
    query_vec = model.encode([query], normalize_embeddings=True)[0].tolist()

    # Cosine distance: 0.0 = identical meaning, 2.0 = opposite
    distance = PolicyChunk.embedding.cosine_distance(query_vec).label("distance")

    stmt = (
        select(PolicyChunk, distance)
        .order_by(distance)
        .limit(top_k)
    )
    rows = db.execute(stmt).all()

    results: list[dict[str, Any]] = []
    for chunk, dist in rows:
        results.append(
            {
                "source_file": chunk.source_file,
                "title": chunk.title,
                "similarity": round(1.0 - float(dist), 3),
                "content": chunk.content,
            }
        )
    return results