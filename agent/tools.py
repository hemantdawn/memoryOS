"""Whitelisted agent tools for Remindly.

These tools are intentionally small wrappers around existing services. The
agent/router layer should call only tools from this registry.
"""

from typing import Any, Callable, Dict, Optional

from memory.memory_retriever import semantic_search
from tasks.task_service import complete_task, create_task, query_tasks


def semantic_search_tool(query: str, username: Optional[str] = None,
                         family_id: Optional[int] = None) -> Dict[str, Any]:
    return {
        "results": semantic_search(query, username=username, family_id=family_id),
    }


def query_tasks_tool(extracted: Dict[str, Any], username: Optional[str] = None,
                     family_id: Optional[int] = None) -> Dict[str, Any]:
    return query_tasks(extracted, username=username, family_id=family_id)


def create_task_tool(extracted: Dict[str, Any], raw_text: str, username: Optional[str] = None,
                     family_id: Optional[int] = None) -> Dict[str, Any]:
    return create_task(extracted, raw_text, username=username, family_id=family_id)


def complete_task_tool(reminder_id: int, username: Optional[str] = None,
                       family_id: Optional[int] = None) -> Dict[str, Any]:
    complete_task(reminder_id, username=username, family_id=family_id)
    return {"success": True, "completed_id": reminder_id}


TOOL_REGISTRY: Dict[str, Callable[..., Dict[str, Any]]] = {
    "semantic_search": semantic_search_tool,
    "query_tasks": query_tasks_tool,
    "create_task": create_task_tool,
    "complete_task": complete_task_tool,
}

