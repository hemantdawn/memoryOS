#!/usr/bin/env python3
"""Test harness for WhereThings NLU extraction."""

import sys
sys.path.insert(0, "..")

from agent.nlu import extract_intent

TEST_CASES = [
    # STORE_LOCATION
    ("I kept my passport in the grey drawer under the TV", "STORE_LOCATION"),
    ("My degree is in the blue bag on the top shelf of the bedroom cupboard", "STORE_LOCATION"),
    ("Put the charger on the study table", "STORE_LOCATION"),
    ("Keys are hanging on the hook near the main door", "STORE_LOCATION"),

    # QUERY_LOCATION
    ("Where is my passport?", "QUERY_LOCATION"),
    ("Where did I keep my degree certificate?", "QUERY_LOCATION"),
    ("Find my charger", "QUERY_LOCATION"),
    ("Which shelf has my books?", "QUERY_LOCATION"),

    # STORE_REMINDER
    ("Coffee powder is almost over, remind me to buy it", "STORE_REMINDER"),
    ("Need to get vegetables when I go to the market", "STORE_REMINDER"),
    ("Milk is finishing, add it to my list", "STORE_REMINDER"),

    # QUERY_REMINDER
    ("What do I need to buy?", "QUERY_REMINDER"),
    ("Show me my reminders", "QUERY_REMINDER"),
    ("What's on my grocery list?", "QUERY_REMINDER"),

    # UPDATE
    ("I moved my charger to the living room", "UPDATE"),
    ("The passport is now in the locker, not the drawer", "UPDATE"),

    # DELETE
    ("I threw away the old charger", "DELETE"),
    ("Remove passport from my list, I know where it is", "DELETE"),
]


def run_tests():
    passed = 0
    failed = 0

    for utterance, expected_intent in TEST_CASES:
        extracted, error = extract_intent(utterance)

        if error:
            print(f"FAIL: {utterance!r}")
            print(f"  Error: {error}")
            failed += 1
            continue

        actual_intent = extracted.get("intent", "UNKNOWN")
        confidence = extracted.get("confidence", 0)

        if actual_intent == expected_intent:
            print(f"PASS: {utterance!r} -> {actual_intent} (conf: {confidence:.2f})")
            passed += 1
        else:
            print(f"FAIL: {utterance!r}")
            print(f"  Expected: {expected_intent}, Got: {actual_intent} (conf: {confidence:.2f})")
            failed += 1

    print(f"\n{'='*50}")
    print(f"Results: {passed} passed, {failed} failed out of {len(TEST_CASES)}")

    return failed == 0


if __name__ == "__main__":
    success = run_tests()
    sys.exit(0 if success else 1)
