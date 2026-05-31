#!/usr/bin/env python3
"""Tests for nested location storage and retrieval."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import database as db
from app.handlers import handle_store_location


class DbLocationPathTests(unittest.TestCase):
    def setUp(self):
        self.original_db_path = db.DB_PATH
        self.tempdir = tempfile.TemporaryDirectory()
        db.DB_PATH = os.path.join(self.tempdir.name, "test-wherethings.db")
        db.init_db()

    def tearDown(self):
        db.DB_PATH = self.original_db_path
        self.tempdir.cleanup()

    def test_nested_location_returns_innermost_to_outermost_path(self):
        db.upsert_memory(
            object_name="10th marksheet",
            location_chain=["first drawer", "living room", "first floor"],
            context_note=None,
            confidence=0.99,
            raw_utterance="I kept my 10th marksheet in first drawer > living room > first floor",
        )

        results = db.search_object("marksheet")

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["location_chain"], ["first drawer", "living room", "first floor"])
        self.assertEqual(results[0]["location_path"], "first drawer > living room > first floor")

    def test_search_objects_by_location_returns_all_matching_memories(self):
        db.upsert_memory(
            object_name="passport",
            location_chain=["first floor livingroom drawer"],
            context_note=None,
            confidence=0.95,
            raw_utterance="i have kept my passport in first floor livingroom drawer",
        )
        db.upsert_memory(
            object_name="10th markscard",
            location_chain=["first floor livingroom drawer"],
            context_note=None,
            confidence=0.95,
            raw_utterance="i have kept my 10th markscard in first floor livingroom drawer",
        )
        db.upsert_memory(
            object_name="12th markscard",
            location_chain=["blue colour file", "sister's almirah"],
            context_note=None,
            confidence=0.95,
            raw_utterance="my 12th markscard is in a blue colour file which is in my sister's almirah",
        )

        results = db.search_objects_by_location("first floor living room drawer")

        self.assertEqual(
            [item["object_name"] for item in results],
            ["passport", "10th markscard"],
        )

    def test_search_objects_by_location_ignores_fillers_and_possessives(self):
        db.upsert_memory(
            object_name="passport",
            location_chain=["first floor livingroom drawer"],
            context_note=None,
            confidence=0.95,
            raw_utterance="i have kept my passport in first floor livingroom drawer",
        )
        db.upsert_memory(
            object_name="12th markscard",
            location_chain=["blue colour file", "sister's almirah"],
            context_note=None,
            confidence=0.95,
            raw_utterance="my 12th markscard is in a blue colour file which is in my sister's almirah",
        )

        drawer_results = db.search_objects_by_location("my living room drawer")
        almirah_results = db.search_objects_by_location("sister almirah")

        self.assertEqual([item["object_name"] for item in drawer_results], ["passport"])
        self.assertEqual([item["object_name"] for item in almirah_results], ["12th markscard"])

    def test_semantic_search_finds_document_memory_by_concept_and_location(self):
        db.upsert_memory(
            object_name="10th markscard",
            location_chain=["first floor livingroom drawer"],
            context_note=None,
            confidence=0.95,
            raw_utterance="i have kept my 10th markscard in first floor livingroom drawer",
        )

        results = db.semantic_search("documents in drawer")

        self.assertTrue(results)
        self.assertEqual(results[0]["type"], "memory")
        self.assertEqual(results[0]["title"], "10th markscard")

    def test_semantic_search_finds_reminders_by_related_words(self):
        db.insert_reminder(
            item="helmet",
            reason="carry before event",
            trigger_type="event",
            trigger_value="leaving for office",
            username="alice",
        )

        results = db.semantic_search("office things to bring", username="alice")

        self.assertTrue(results)
        self.assertEqual(results[0]["type"], "reminder")
        self.assertEqual(results[0]["title"], "helmet")

    def test_handle_store_location_stores_multiple_objects_at_same_location(self):
        result = handle_store_location(
            {
                "object": "12th markscard",
                "items": ["12th markscard", "12th migration"],
                "location_chain": ["blue colour file", "sister's almirah"],
                "context_note": None,
                "confidence": 0.95,
            },
            raw_utterance="my 12th markscard, 12th migration is in a blue colour file which is in my sister's almirah",
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["items"], ["12th markscard", "12th migration"])
        self.assertEqual(len(result["memory_ids"]), 2)

        markscard = db.search_object("markscard")
        migration = db.search_object("migration")

        self.assertEqual(markscard[0]["location_path"], "blue colour file > sister's almirah")
        self.assertEqual(migration[0]["location_path"], "blue colour file > sister's almirah")

    def test_owner_aware_documents_do_not_overwrite_each_other(self):
        db.upsert_memory(
            object_name="passport",
            location_chain=["drawer"],
            context_note=None,
            confidence=0.95,
            raw_utterance="i have kept my passport in drawer",
        )
        db.upsert_memory(
            object_name="mom's passport",
            location_chain=["locker"],
            context_note=None,
            confidence=0.95,
            raw_utterance="i have kept my mom's passport in locker",
        )

        my_passport = db.get_active_memory_by_object("passport")
        moms_passport = db.get_active_memory_by_object("mom's passport")

        self.assertEqual(my_passport["object_name"], "passport")
        self.assertIsNone(my_passport["owner"])
        self.assertEqual(my_passport["object_type"], "passport")
        self.assertEqual(my_passport["location_path"], "drawer")

        self.assertEqual(moms_passport["object_name"], "mom's passport")
        self.assertEqual(moms_passport["owner"], "mom")
        self.assertEqual(moms_passport["object_type"], "passport")
        self.assertEqual(moms_passport["location_path"], "locker")

    def test_memories_are_scoped_by_username(self):
        db.upsert_memory(
            object_name="passport",
            location_chain=["alice drawer"],
            context_note=None,
            confidence=0.95,
            raw_utterance="i kept my passport in alice drawer",
            username="alice",
        )
        db.upsert_memory(
            object_name="passport",
            location_chain=["bob locker"],
            context_note=None,
            confidence=0.95,
            raw_utterance="i kept my passport in bob locker",
            username="bob",
        )

        alice_passport = db.get_active_memory_by_object("passport", username="alice")
        bob_passport = db.get_active_memory_by_object("passport", username="bob")

        self.assertEqual(alice_passport["location_path"], "alice drawer")
        self.assertEqual(bob_passport["location_path"], "bob locker")
        self.assertEqual(db.search_object("passport", username="alice")[0]["location_path"], "alice drawer")
        self.assertEqual(db.search_object("passport", username="bob")[0]["location_path"], "bob locker")

    def test_memory_delete_by_id_is_scoped_by_username(self):
        created = db.upsert_memory(
            object_name="passport",
            location_chain=["alice drawer"],
            context_note=None,
            confidence=0.95,
            raw_utterance="i kept my passport in alice drawer",
            username="alice",
        )

        self.assertFalse(db.delete_memory_by_id(created["memory_id"], username="bob"))
        self.assertTrue(db.delete_memory_by_id(created["memory_id"], username="alice"))

    def test_owner_aliases_map_to_same_document_identity(self):
        db.upsert_memory(
            object_name="moms passport",
            location_chain=["drawer"],
            context_note=None,
            confidence=0.95,
            raw_utterance="i have kept moms passport in drawer",
        )

        db.upsert_memory(
            object_name="mother's passport",
            location_chain=["locker"],
            context_note=None,
            confidence=0.95,
            raw_utterance="i have kept mother's passport in locker",
        )

        moms_passport = db.get_active_memory_by_object("mom's passport")
        self.assertEqual(moms_passport["object_name"], "mom's passport")
        self.assertEqual(moms_passport["location_path"], "locker")
        self.assertEqual(len(db.search_object("passport")), 1)

    def test_find_similar_memories_by_object_type(self):
        db.upsert_memory(
            object_name="mom's passport",
            location_chain=["locker"],
            context_note=None,
            confidence=0.95,
            raw_utterance="i have kept my mom's passport in locker",
        )
        db.upsert_memory(
            object_name="dad's passport",
            location_chain=["drawer"],
            context_note=None,
            confidence=0.95,
            raw_utterance="i have kept my dad's passport in drawer",
        )

        similar = db.find_similar_memories("passport")

        self.assertEqual(
            {memory["object_name"] for memory in similar},
            {"mom's passport", "dad's passport"},
        )

    def test_delete_memory_by_id_removes_memory_and_history(self):
        created = db.upsert_memory(
            object_name="passport",
            location_chain=["grey drawer", "living room"],
            context_note=None,
            confidence=0.99,
            raw_utterance="I kept my passport in the grey drawer",
        )

        deleted = db.delete_memory_by_id(created["memory_id"])

        self.assertTrue(deleted)
        self.assertEqual(db.search_object("passport"), [])

        conn = db.get_connection()
        count = conn.execute(
            "SELECT COUNT(*) AS count FROM memory_history WHERE memory_id = ?",
            (created["memory_id"],)
        ).fetchone()["count"]
        place_count = conn.execute(
            "SELECT COUNT(*) AS count FROM places",
        ).fetchone()["count"]
        conn.close()
        self.assertEqual(count, 0)
        self.assertEqual(place_count, 0)


if __name__ == "__main__":
    unittest.main()
