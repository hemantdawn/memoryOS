"""Memory retrieval helpers."""

from typing import Any, Dict, List, Optional

from app import database as db


def search_memory(query: str, username: Optional[str] = None,
                  family_id: Optional[int] = None) -> List[Dict[str, Any]]:
    return db.search_object(query, username=username, family_id=family_id)


def semantic_search(query: str, username: Optional[str] = None,
                    family_id: Optional[int] = None) -> List[Dict[str, Any]]:
    return db.semantic_search(query, username=username, family_id=family_id)
