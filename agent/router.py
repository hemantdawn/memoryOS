"""Agent tool router."""

from typing import Any, Dict

from agent.tools import TOOL_REGISTRY


def run_tool(tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    if tool_name not in TOOL_REGISTRY:
        return {"success": False, "error": f"Unsupported tool: {tool_name}"}
    return TOOL_REGISTRY[tool_name](**arguments)

