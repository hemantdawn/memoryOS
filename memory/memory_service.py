"""Memory write/query service facade."""

from typing import Any, Dict, Optional

from app.handlers import handle_query_location, handle_query_objects_in_location, handle_store_location
from app.handlers import handle_update, handle_delete


def store_memory(extracted: Dict[str, Any], raw_text: str, username: Optional[str] = None,
                 family_id: Optional[int] = None) -> Dict[str, Any]:
    return handle_store_location(extracted, raw_text, username=username, family_id=family_id)


def query_memory(extracted: Dict[str, Any], username: Optional[str] = None,
                 family_id: Optional[int] = None) -> Dict[str, Any]:
    return handle_query_location(extracted, username=username, family_id=family_id)


def query_objects_in_location(extracted: Dict[str, Any], username: Optional[str] = None,
                              family_id: Optional[int] = None) -> Dict[str, Any]:
    return handle_query_objects_in_location(extracted, username=username, family_id=family_id)


def update_memory(extracted: Dict[str, Any], raw_text: str, username: Optional[str] = None,
                  family_id: Optional[int] = None) -> Dict[str, Any]:
    return handle_update(extracted, raw_text, username=username, family_id=family_id)


def delete_memory(extracted: Dict[str, Any], raw_text: str, username: Optional[str] = None,
                  family_id: Optional[int] = None) -> Dict[str, Any]:
    return handle_delete(extracted, raw_text, username=username, family_id=family_id)
