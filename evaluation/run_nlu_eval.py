#!/usr/bin/env python3
"""Run stateless NLU checks against evaluation/eval_dataset.jsonl."""

import json
import sys
from pathlib import Path
from typing import Any, Dict, Optional

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agent.nlu import extract_with_mode, extract_with_rules


MODE_TO_INTENT = {
    "store_location": "STORE_LOCATION",
    "query_location": "QUERY_LOCATION",
    "store_reminder": "STORE_REMINDER",
    "query_reminder": "QUERY_REMINDER",
    "update": "UPDATE",
    "delete": "DELETE",
}


SKIP_MODES = {
    "pending_location_confirmation",
    "pending_reminder_duration",
}


def load_rows(path: Path):
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                yield json.loads(line)


def forced_intent_for_mode(mode: str) -> Optional[str]:
    return MODE_TO_INTENT.get(mode)


def value_at(data: Dict[str, Any], field: str) -> Any:
    current: Any = data
    for part in field.split("."):
        if not isinstance(current, dict):
            return None
        current = current.get(part)
    return current


def compare_expected_fields(row: Dict[str, Any], extracted: Dict[str, Any]) -> list:
    expected = row.get("expected") or {}
    failures = []

    for field in ("object", "location_chain", "items", "context_note"):
        if field in expected and normalize_value(extracted.get(field)) != normalize_value(expected[field]):
            failures.append(f"{field}: expected {expected[field]!r}, got {extracted.get(field)!r}")

    if "trigger" in expected and normalize_value(extracted.get("trigger")) != normalize_value(expected["trigger"]):
        failures.append(f"trigger: expected {expected['trigger']!r}, got {extracted.get('trigger')!r}")

    return failures


def normalize_value(value: Any) -> Any:
    if isinstance(value, str):
        return value.lower()
    if isinstance(value, list):
        return [normalize_value(item) for item in value]
    if isinstance(value, dict):
        return {key: normalize_value(item) for key, item in value.items()}
    return value


def extract_offline(text: str, mode: str):
    forced_intent = forced_intent_for_mode(mode)
    if forced_intent:
        return extract_with_mode(text, forced_intent)
    return extract_with_rules(text)


def main() -> int:
    dataset_path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "evaluation" / "eval_dataset.jsonl"
    rows = list(load_rows(dataset_path))
    checked = 0
    passed = 0
    failures = []

    for row in rows:
        if row.get("split") in {"stateful", "future"} or row.get("mode") in SKIP_MODES:
            continue
        if row.get("requires_llm_fallback") or "missing_location" in row.get("checks", []):
            continue

        checked += 1
        mode = row.get("mode", "auto")
        extracted = extract_offline(row["text"], mode)

        row_failures = []
        if extracted is None:
            if row["expected_intent"] == "UNKNOWN":
                passed += 1
                continue
            row_failures.append("no rule-based extraction")
        else:
            expected_intent = row["expected_intent"]
            if extracted.get("intent") != expected_intent:
                row_failures.append(
                    f"intent: expected {expected_intent}, got {extracted.get('intent')}"
                )
            row_failures.extend(compare_expected_fields(row, extracted))

        if row_failures:
            failures.append((row, row_failures, extracted))
        else:
            passed += 1

    for row, row_failures, extracted in failures:
        print(f"FAIL {row['id']}: {row['text']}")
        for failure in row_failures:
            print(f"  - {failure}")
        if extracted is not None:
            print(f"  extracted={json.dumps(extracted, ensure_ascii=False)}")

    print(f"\nChecked {checked} stateless cases: {passed} passed, {len(failures)} failed")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
