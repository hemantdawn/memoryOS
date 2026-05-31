"""Document loading utilities for future note/document RAG."""

from pathlib import Path
from typing import Dict, List


def load_text_documents(directory: str) -> List[Dict[str, str]]:
    root = Path(directory)
    documents = []
    for path in sorted(root.glob("**/*.txt")):
        documents.append({"path": str(path), "text": path.read_text(encoding="utf-8")})
    return documents

