#!/usr/bin/env python3
"""Tests for semantic write-safety checks."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.main import pre_extraction_safety_issue, semantic_safety_issue


class SemanticSafetyTests(unittest.TestCase):
    def test_clear_imperfect_reminder_has_no_safety_issue(self):
        issue = semantic_safety_issue(
            "STORE_REMINDER",
            {
                "object": "protein powder",
                "items": ["protein powder"],
                "trigger": {"type": "event", "value": "leaving for gym"},
            },
        )

        self.assertIsNone(issue)

    def test_vague_reminder_item_requires_clarification(self):
        issue = semantic_safety_issue(
            "STORE_REMINDER",
            {
                "object": "it",
                "items": ["it"],
                "trigger": {"type": None, "value": None},
            },
        )

        self.assertEqual(issue, "I need the reminder item before saving it.")

    def test_unparsed_store_location_object_requires_clarification(self):
        issue = semantic_safety_issue(
            "STORE_LOCATION",
            {
                "object": "remind to take protein powder before leaving for gym",
                "location_chain": ["drawer"],
            },
        )

        self.assertEqual(
            issue,
            "I understood this as a location memory, but the item name looks unclear. Could you rephrase it?",
        )

    def test_vague_location_query_requires_clarification(self):
        issue = semantic_safety_issue(
            "QUERY_LOCATION",
            {
                "object": "it",
                "location_chain": [],
            },
        )

        self.assertEqual(issue, "I need the item name before I can search for it.")

    def test_vague_delete_requires_clarification(self):
        issue = semantic_safety_issue(
            "DELETE",
            {
                "object": "it",
                "location_chain": [],
            },
        )

        self.assertEqual(issue, "I need the item name before deleting a memory.")

    def test_malformed_where_kept_sentence_is_rejected_before_extraction(self):
        issue = pre_extraction_safety_issue("where passport kept in drawer")

        self.assertEqual(
            issue,
            "I can see an item and a place, but the sentence is ambiguous. Please ask like 'Where is my passport?' or save like 'I kept my passport in the drawer.'",
        )

    def test_word_salad_is_rejected_before_extraction(self):
        issue = pre_extraction_safety_issue("drawer passport maybe office tomorrow")

        self.assertEqual(
            issue,
            "I could not tell whether this is a memory, reminder, or question. Could you rephrase it as a full sentence?",
        )


if __name__ == "__main__":
    unittest.main()
