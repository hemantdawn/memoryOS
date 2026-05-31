"""Minimal agent workflow scaffold."""

from typing import Any, Dict, List

from agent.router import run_tool


def execute_plan(plan: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    observations = []
    for step in plan:
        observations.append(
            run_tool(step.get("tool", ""), step.get("arguments", {}))
        )
    return observations

