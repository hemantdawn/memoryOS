"""Embedding interface scaffold.

The current app is local-first and does not require embeddings yet. This module
keeps the boundary ready for a future local embedding model.
"""

from typing import List


def embed_texts(texts: List[str]) -> List[List[float]]:
    return [[float(len(text)), float(sum(ord(char) for char in text) % 997)] for text in texts]

