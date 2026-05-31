#!/usr/bin/env python3
"""Tests for family accounts, shared memories, and assigned reminders."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import database as db
from app.handlers import handle_query_location, handle_query_reminder, handle_store_location, handle_store_reminder
from app.responder import format_query_reminder_response


class FamilyAccountTests(unittest.TestCase):
    def setUp(self):
        self.original_db_path = db.DB_PATH
        self.tempdir = tempfile.TemporaryDirectory()
        db.DB_PATH = os.path.join(self.tempdir.name, "test-family.db")
        db.init_db()
        self.admin = db.create_user_with_family("alice", "secret", "Alice", "Home")
        self.family_id = self.admin["family_id"]
        db.create_user_in_family("dad", "secret", self.family_id, "Dad")

    def tearDown(self):
        db.DB_PATH = self.original_db_path
        self.tempdir.cleanup()

    def test_family_member_can_query_shared_memory(self):
        stored = handle_store_location(
            {
                "object": "passport",
                "items": ["passport"],
                "location_chain": ["drawer"],
                "context_note": None,
                "confidence": 0.95,
            },
            raw_utterance="i kept passport in drawer",
            username="alice",
            family_id=self.family_id,
        )
        self.assertTrue(stored["success"])

        queried = handle_query_location(
            {"object": "passport"},
            username="dad",
            family_id=self.family_id,
        )

        self.assertTrue(queried["found"])
        self.assertEqual(queried["results"][0]["location_path"], "drawer")

    def test_assigned_family_reminder_sets_assignee(self):
        result = handle_store_reminder(
            {
                "object": "milk",
                "items": ["milk"],
                "context_note": "assigned family reminder",
                "trigger": {"type": None, "value": None},
            },
            raw_utterance="remind dad to buy milk",
            username="alice",
            family_id=self.family_id,
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["assigned_to_username"], "dad")
        reminder = db.get_reminders(username="alice", family_id=self.family_id)[0]
        self.assertEqual(reminder["assigned_to_username"], "dad")

    def test_family_invite_lets_member_choose_own_password(self):
        invite = db.create_family_invite(self.family_id, "alice")

        self.assertTrue(invite["success"])
        joined = db.create_user_with_invite("mom", "mom-secret", invite["code"], display_name="Mom")

        self.assertTrue(joined["success"])
        self.assertEqual(joined["family_id"], self.family_id)
        self.assertIsNotNone(db.authenticate_user("mom", "mom-secret"))
        active_invites = db.get_family_invites(self.family_id)
        self.assertEqual(active_invites, [])

    def test_pending_action_persists_in_database_per_user_and_type(self):
        db.upsert_pending_action(
            "alice",
            "reminder_duration",
            {"reminder_ids": [1], "mode": "auto"},
        )
        db.upsert_pending_action(
            "dad",
            "reminder_duration",
            {"reminder_ids": [2], "mode": "auto"},
        )

        self.assertEqual(
            db.get_pending_action("alice", "reminder_duration")["reminder_ids"],
            [1],
        )
        self.assertEqual(
            db.get_pending_action("dad", "reminder_duration")["reminder_ids"],
            [2],
        )

        db.clear_pending_action("alice", "reminder_duration")

        self.assertIsNone(db.get_pending_action("alice", "reminder_duration"))
        self.assertEqual(
            db.get_pending_action("dad", "reminder_duration")["reminder_ids"],
            [2],
        )

    def test_duplicate_family_task_requires_confirmation(self):
        first = handle_store_reminder(
            {
                "object": "milk",
                "items": ["milk"],
                "context_note": "assigned family reminder",
                "trigger": {"type": None, "value": None},
            },
            raw_utterance="remind dad to buy milk",
            username="alice",
            family_id=self.family_id,
        )
        self.assertTrue(first["success"])

        duplicate = handle_store_reminder(
            {
                "object": "milk",
                "items": ["milk"],
                "context_note": "assigned family reminder",
                "trigger": {"type": None, "value": None},
            },
            raw_utterance="remind alice to buy milk",
            username="alice",
            family_id=self.family_id,
        )

        self.assertFalse(duplicate["success"])
        self.assertTrue(duplicate["requires_task_confirmation"])
        self.assertEqual(duplicate["similar_tasks"][0]["assigned_to_username"], "dad")

    def test_assigned_reminder_response_is_personalized_for_assignee_creator_and_others(self):
        db.create_user_in_family("mom", "secret", self.family_id, "Mom")
        db.insert_reminder(
            item="buy vegetables",
            reason="assigned family reminder",
            trigger_type="event",
            trigger_value="leaving for home",
            username="alice",
            family_id=self.family_id,
            assigned_to_username="dad",
        )

        dad_result = handle_query_reminder(
            {"trigger": {"type": "event", "value": "leaving for home"}},
            username="dad",
            family_id=self.family_id,
        )
        alice_result = handle_query_reminder(
            {"trigger": {"type": "event", "value": "leaving for home"}},
            username="alice",
            family_id=self.family_id,
        )
        mom_result = handle_query_reminder(
            {"trigger": {"type": "event", "value": "leaving for home"}},
            username="mom",
            family_id=self.family_id,
        )

        self.assertIn("- You need to buy vegetables", format_query_reminder_response(dad_result))
        self.assertIn("- You asked dad to buy vegetables", format_query_reminder_response(alice_result))
        self.assertIn("- dad has a reminder to buy vegetables", format_query_reminder_response(mom_result))

    def test_once_assigned_reminder_is_completed_when_assignee_triggers_it(self):
        reminder_id = db.insert_reminder(
            item="buy vegetables",
            reason="assigned family reminder",
            trigger_type="event",
            trigger_value="leaving for home",
            username="alice",
            family_id=self.family_id,
            assigned_to_username="dad",
        )
        db.update_reminder_lifecycle([reminder_id], scope="once", family_id=self.family_id)

        result = handle_query_reminder(
            {"trigger": {"type": "event", "value": "leaving for home"}},
            username="dad",
            family_id=self.family_id,
        )

        self.assertEqual([reminder["item"] for reminder in result["reminders"]], ["buy vegetables"])
        active = db.get_reminders_filtered(
            trigger_type="event",
            trigger_value="leaving for home",
            family_id=self.family_id,
        )
        self.assertEqual(active, [])


if __name__ == "__main__":
    unittest.main()
