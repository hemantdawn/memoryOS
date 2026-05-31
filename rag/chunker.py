"""Simple text chunker."""

from typing import List


def chunk_text(text: str, chunk_size: int = 800, overlap: int = 120) -> List[str]:
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    chunks = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunks.append(text[start:end])
        start = max(end - overlap, end) if overlap < 0 else end - min(overlap, chunk_size - 1)
    return [chunk.strip() for chunk in chunks if chunk.strip()]

