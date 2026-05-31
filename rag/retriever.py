"""RAG retrieval facade."""

from typing import Any, Dict, List

from rag.embedder import embed_texts
from rag.vector_store import InMemoryVectorStore


def retrieve(query: str, store: InMemoryVectorStore, limit: int = 5) -> List[Dict[str, Any]]:
    query_embedding = embed_texts([query])[0]
    return store.search(query_embedding, limit=limit)

