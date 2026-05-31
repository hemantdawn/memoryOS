"""Tiny in-memory vector store scaffold for tests and demos."""

from math import sqrt
from typing import Any, Dict, List


def _cosine(left: List[float], right: List[float]) -> float:
    dot = sum(a * b for a, b in zip(left, right))
    left_norm = sqrt(sum(a * a for a in left)) or 1.0
    right_norm = sqrt(sum(b * b for b in right)) or 1.0
    return dot / (left_norm * right_norm)


class InMemoryVectorStore:
    def __init__(self) -> None:
        self._rows: List[Dict[str, Any]] = []

    def add(self, embedding: List[float], payload: Dict[str, Any]) -> None:
        self._rows.append({"embedding": embedding, "payload": payload})

    def search(self, embedding: List[float], limit: int = 5) -> List[Dict[str, Any]]:
        rows = [
            {"score": _cosine(embedding, row["embedding"]), "payload": row["payload"]}
            for row in self._rows
        ]
        return sorted(rows, key=lambda row: row["score"], reverse=True)[:limit]

