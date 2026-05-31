#!/usr/bin/env python3
"""Tests for duplicate location memory confirmation."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import database as db
from app.handlers import handle_store_location
from app.responder import generate_response


class LocationDuplicateConfirmationTests(unittest.TestCase):
    def setUp(self):
        self.original_db_path = db.DB_PATH
        self.tempdir = tempfile.TemporaryDirectory()
        db.DB_PATH = os.path.join(self.tempdir.name, "test-duplicates.db")
        db.init_db()

    def tearDown(self):
        db.DB_PATH = self.original_db_path
        self.tempdir.cleanup()

    def test_duplicate_store_location_requires_confirmation(self):
        first = handle_store_location(
            {
                "object": "passport",
                "location_chain": ["drawer"],
                "context_note": None,
                "confidence": 0.95,
            },
            raw_utterance="i have kept my passport in drawer",
        )
        self.assertTrue(first["success"])

        duplicate = handle_store_location(
            {
                "object": "passport",
                "location_chain": ["locker"],
                "context_note": None,
                "confidence": 0.95,
            },
            raw_utterance="i have kept my passport in locker",
        )

        self.assertFalse(duplicate["success"])
        self.assertTrue(duplicate["requires_duplicate_confirmation"])
        self.assertEqual(duplicate["existing_memory"]["location_path"], "drawer")

        reply = generate_response(duplicate, "STORE_LOCATION")
        self.assertIn("I already have passport stored in drawer", reply)
        self.assertIn("update it", reply)
        self.assertIn("save as <document name>", reply)

    def test_confirmed_duplicate_updates_existing_memory(self):
        handle_store_location(
            {
                "object": "passport",
                "location_chain": ["drawer"],
                "context_note": None,
                "confidence": 0.95,
            },
            raw_utterance="i have kept my passport in drawer",
        )

        updated = handle_store_location(
            {
                "object": "passport",
                "location_chain": ["locker"],
                "context_note": None,
                "confidence": 0.95,
            },
            raw_utterance="i have kept my passport in locker",
            confirm_duplicate_update=True,
        )

        self.assertTrue(updated["success"])
        self.assertTrue(updated["updated_existing"])

        memory = db.get_active_memory_by_object("passport")
        self.assertEqual(memory["location_path"], "locker")

    def test_similar_document_requires_confirmation(self):
        handle_store_location(
            {
                "object": "mom's passport",
                "location_chain": ["locker"],
                "context_note": None,
                "confidence": 0.95,
            },
            raw_utterance="i have kept my mom's passport in locker",
        )

        similar = handle_store_location(
            {
                "object": "passport",
                "location_chain": ["drawer"],
                "context_note": None,
                "confidence": 0.95,
            },
            raw_utterance="i have kept my passport in drawer",
        )

        self.assertFalse(similar["success"])
        self.assertTrue(similar["requires_similar_confirmation"])
        self.assertEqual(similar["similar_memories"][0]["object_name"], "mom's passport")

        reply = generate_response(similar, "STORE_LOCATION")
        self.assertIn("I found similar documents", reply)
        self.assertIn("1. mom's passport in locker", reply)
        self.assertIn("update 1", reply)

    def test_skip_similar_confirmation_saves_new_memory(self):
        handle_store_location(
            {
                "object": "mom's passport",
                "location_chain": ["locker"],
                "context_note": None,
                "confidence": 0.95,
            },
            raw_utterance="i have kept my mom's passport in locker",
        )

        result = handle_store_location(
            {
                "object": "passport",
                "location_chain": ["drawer"],
                "context_note": None,
                "confidence": 0.95,
            },
            raw_utterance="i have kept my passport in drawer",
            skip_similar_confirmation=True,
        )

        self.assertTrue(result["success"])
        self.assertEqual(db.get_active_memory_by_object("passport")["location_path"], "drawer")
        self.assertEqual(db.get_active_memory_by_object("mom's passport")["location_path"], "locker")


if __name__ == "__main__":
    unittest.main()
