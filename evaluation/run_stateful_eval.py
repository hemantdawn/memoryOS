#!/usr/bin/env python3
"""Run stateful product-flow checks against evaluation/eval_dataset.jsonl."""

import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import database as db
from app.handlers import handle_store_location
from app.main import parse_reminder_duration
from agent.nlu import extract_with_rules


USERNAME = "eval-user"


def load_rows(path: Path) -> List[Dict[str, Any]]:
    with path.open("r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def normalize(value: Any) -> Any:
    if isinstance(value, str):
        return value.lower()
    if isinstance(value, list):
        return [normalize(item) for item in value]
    if isinstance(value, dict):
        return {key: normalize(item) for key, item in value.items()}
    return value


def seed_location_memory(object_name: str, location_chain: List[str]) -> None:
    result = handle_store_location(
        {
            "object": object_name,
            "items": [object_name],
            "location_chain": location_chain,
            "context_note": None,
            "confidence": 0.95,
        },
        raw_utterance=f"seed {object_name} in {' '.join(location_chain)}",
        username=USERNAME,
    )
    if not result.get("success"):
        raise AssertionError(f"Could not seed {object_name}: {result}")


def apply_preconditions(row: Dict[str, Any]) -> None:
    for precondition in row.get("preconditions", []):
        action = precondition.get("action")
        if action == "store_location":
            seed_location_memory(
                precondition["object"],
                precondition.get("location_chain", []),
            )
        elif action == "pending_similar_confirmation":
            for similar_object in precondition.get("similar_objects", []):
                seed_location_memory(similar_object, ["locker"])
        else:
            raise AssertionError(f"Unsupported precondition action: {action}")


def run_location_flow(row: Dict[str, Any]) -> List[str]:
    failures = []
    apply_preconditions(row)

    expected_behavior = row.get("expected_behavior")
    expected = row.get("expected") or {}

    if row.get("mode") == "pending_location_confirmation":
        if expected_behavior == "SAVE_CURRENT_OBJECT_WITHOUT_SIMILAR_UPDATE":
            result = handle_store_location(
                {
                    "object": expected.get("object", "passport"),
                    "items": [expected.get("object", "passport")],
                    "location_chain": ["drawer"],
                    "context_note": None,
                    "confidence": 0.95,
                },
                raw_utterance=row["text"],
                skip_similar_confirmation=True,
                username=USERNAME,
            )
            if not result.get("success"):
                failures.append(f"expected save-as-new success, got {result}")
            memory = db.get_active_memory_by_object(expected.get("object", "passport"), username=USERNAME)
            if not memory or memory.get("location_path") != "drawer":
                failures.append(f"expected {expected.get('object')} in drawer, got {memory}")
            return failures

        if expected_behavior == "UPDATE_SELECTED_SIMILAR_MEMORY":
            selected_object = expected.get("object", "mom's passport")
            result = handle_store_location(
                {
                    "object": selected_object,
                    "items": [selected_object],
                    "location_chain": ["drawer"],
                    "context_note": None,
                    "confidence": 0.95,
                },
                raw_utterance=row["text"],
                confirm_duplicate_update=True,
                username=USERNAME,
            )
            if not result.get("success") or not result.get("updated_existing"):
                failures.append(f"expected selected-memory update success, got {result}")
            memory = db.get_active_memory_by_object(selected_object, username=USERNAME)
            if not memory or memory.get("location_path") != "drawer":
                failures.append(f"expected {selected_object} updated to drawer, got {memory}")
            return failures

        failures.append(f"unsupported pending behavior {expected_behavior}")
        return failures

    extracted = extract_with_rules(row["text"])
    if not extracted:
        failures.append("no rule-based extraction")
        return failures

    if extracted.get("intent") != row.get("expected_intent"):
        failures.append(
            f"intent: expected {row.get('expected_intent')}, got {extracted.get('intent')}"
        )

    result = handle_store_location(extracted, row["text"], username=USERNAME)

    if expected_behavior == "ASK_DUPLICATE_CONFIRMATION":
        if not result.get("requires_duplicate_confirmation"):
            failures.append(f"expected duplicate confirmation, got {result}")
        existing = result.get("existing_memory") or {}
        if normalize(existing.get("location_chain")) != normalize(expected.get("existing_location_chain")):
            failures.append(
                f"existing_location_chain: expected {expected.get('existing_location_chain')}, got {existing.get('location_chain')}"
            )
        if normalize(result.get("new_location_chain")) != normalize(expected.get("new_location_chain")):
            failures.append(
                f"new_location_chain: expected {expected.get('new_location_chain')}, got {result.get('new_location_chain')}"
            )
        return failures

    if expected_behavior == "ASK_SIMILAR_OBJECT_CONFIRMATION":
        if not result.get("requires_similar_confirmation"):
            failures.append(f"expected similar-object confirmation, got {result}")
        similar_objects = [memory["object_name"] for memory in result.get("similar_memories", [])]
        if normalize(similar_objects) != normalize(expected.get("similar_objects", [])):
            failures.append(
                f"similar_objects: expected {expected.get('similar_objects')}, got {similar_objects}"
            )
        return failures

    failures.append(f"unsupported stateful behavior {expected_behavior}")
    return failures


def run_duration_flow(row: Dict[str, Any]) -> List[str]:
    failures = []
    expected = row.get("expected") or {}
    result = parse_reminder_duration(row["text"])

    if not result:
        failures.append("duration parser returned None")
        return failures

    if result.get("scope") != expected.get("scope"):
        failures.append(f"scope: expected {expected.get('scope')}, got {result.get('scope')}")

    expected_expires_at = expected.get("expires_at")
    if expected_expires_at not in {None, "dynamic_future_datetime"}:
        if result.get("expires_at") != expected_expires_at:
            failures.append(
                f"expires_at: expected {expected_expires_at}, got {result.get('expires_at')}"
            )
    elif expected_expires_at is None and result.get("expires_at") is not None:
        failures.append(f"expires_at: expected None, got {result.get('expires_at')}")

    return failures


def run_row(row: Dict[str, Any]) -> List[str]:
    if row.get("split") == "stateful":
        return run_location_flow(row)
    if row.get("mode") == "pending_reminder_duration":
        return run_duration_flow(row)
    return []


def main() -> int:
    dataset_path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "evaluation" / "eval_dataset.jsonl"
    rows = [
        row
        for row in load_rows(dataset_path)
        if row.get("split") == "stateful" or row.get("mode") == "pending_reminder_duration"
    ]

    original_db_path = db.DB_PATH
    checked = 0
    passed = 0
    failures = []

    with tempfile.TemporaryDirectory() as tempdir:
        try:
            for row in rows:
                db.DB_PATH = os.path.join(tempdir, f"{row['id']}.db")
                db.init_db()
                checked += 1
                row_failures = run_row(row)
                if row_failures:
                    failures.append((row, row_failures))
                else:
                    passed += 1
        finally:
            db.DB_PATH = original_db_path

    for row, row_failures in failures:
        print(f"FAIL {row['id']}: {row['text']}")
        for failure in row_failures:
            print(f"  - {failure}")

    print(f"\nChecked {checked} stateful/pending cases: {passed} passed, {len(failures)} failed")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
