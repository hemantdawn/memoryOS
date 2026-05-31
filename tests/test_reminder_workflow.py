#!/usr/bin/env python3
"""Tests for multi-item reminder storage and event queries."""

import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import database as db
from app.handlers import handle_query_reminder, handle_store_reminder
from app.responder import format_query_reminder_response


class ReminderWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.original_db_path = db.DB_PATH
        self.tempdir = tempfile.TemporaryDirectory()
        db.DB_PATH = os.path.join(self.tempdir.name, "test-reminders.db")
        db.init_db()

    def tearDown(self):
        db.DB_PATH = self.original_db_path
        self.tempdir.cleanup()

    def test_event_reminder_stores_multiple_items_and_queries_by_trigger(self):
        store_result = handle_store_reminder(
            {
                "object": "helmet",
                "items": ["helmet", "bike keys", "id card"],
                "context_note": "carry before event",
                "trigger": {"type": "event", "value": "leaving for office"},
            },
            raw_utterance="before leaving for office remind me to take my helmet, bike keys, id card",
        )

        self.assertTrue(store_result["success"])
        self.assertEqual(len(store_result["reminder_ids"]), 3)
        self.assertTrue(store_result["requires_duration_confirmation"])

        query_result = handle_query_reminder(
            {
                "trigger": {"type": "event", "value": "leaving for office"},
            }
        )

        self.assertTrue(query_result["success"])
        self.assertEqual([item["item"] for item in query_result["reminders"]], ["helmet", "bike keys", "id card"])

        reply = format_query_reminder_response(query_result)
        self.assertIn("For leaving for office, remember to carry:", reply)
        self.assertIn("- helmet", reply)
        self.assertIn("- bike keys", reply)
        self.assertIn("- id card", reply)

    def test_once_event_reminder_is_completed_after_trigger_query(self):
        reminder_id = db.insert_reminder(
            item="protein powder",
            reason="carry before event",
            trigger_type="event",
            trigger_value="leaving for gym",
        )
        db.update_reminder_lifecycle([reminder_id], scope="once")

        query_result = handle_query_reminder(
            {
                "trigger": {"type": "event", "value": "leaving for gym"},
            }
        )

        self.assertEqual([item["item"] for item in query_result["reminders"]], ["protein powder"])
        self.assertEqual(
            db.get_reminders_filtered(trigger_type="event", trigger_value="leaving for gym"),
            []
        )
        completed = db.get_reminders_filtered(
            trigger_type="event",
            trigger_value="leaving for gym",
            include_done=True,
        )
        self.assertIsNotNone(completed[0]["done_at"])

    def test_recurring_event_reminder_stays_after_trigger_query(self):
        reminder_id = db.insert_reminder(
            item="helmet",
            reason="carry before event",
            trigger_type="event",
            trigger_value="leaving for office",
        )
        db.update_reminder_lifecycle([reminder_id], scope="recurring")

        handle_query_reminder(
            {
                "trigger": {"type": "event", "value": "leaving for office"},
            }
        )

        active = db.get_reminders_filtered(trigger_type="event", trigger_value="leaving for office")
        self.assertEqual([item["item"] for item in active], ["helmet"])
        self.assertIsNotNone(active[0]["last_triggered_at"])

    def test_expired_reminder_is_hidden_from_active_queries(self):
        db.insert_reminder(
            item="old ticket",
            reason="carry before event",
            trigger_type="event",
            trigger_value="leaving for trip",
            scope="until_date",
            expires_at="2000-01-01 00:00:00",
        )

        self.assertEqual(
            db.get_reminders_filtered(trigger_type="event", trigger_value="leaving for trip"),
            []
        )

    def test_delete_reminder_by_id_removes_reminder(self):
        reminder_id = db.insert_reminder(
            item="helmet",
            reason="carry before event",
            trigger_type="event",
            trigger_value="leaving for office",
        )

        deleted = db.delete_reminder_by_id(reminder_id)

        self.assertTrue(deleted)
        self.assertEqual(
            db.get_reminders_filtered(trigger_type="event", trigger_value="leaving for office"),
            []
        )

    def test_reminders_are_scoped_by_username(self):
        db.insert_reminder(
            item="helmet",
            reason="carry before event",
            trigger_type="event",
            trigger_value="leaving for office",
            username="alice",
        )
        db.insert_reminder(
            item="wallet",
            reason="carry before event",
            trigger_type="event",
            trigger_value="leaving for office",
            username="bob",
        )

        alice = db.get_reminders_filtered(
            trigger_type="event",
            trigger_value="leaving for office",
            username="alice",
        )
        bob = db.get_reminders_filtered(
            trigger_type="event",
            trigger_value="leaving for office",
            username="bob",
        )

        self.assertEqual([item["item"] for item in alice], ["helmet"])
        self.assertEqual([item["item"] for item in bob], ["wallet"])

    def test_reminder_delete_by_id_is_scoped_by_username(self):
        reminder_id = db.insert_reminder(
            item="helmet",
            reason="carry before event",
            trigger_type="event",
            trigger_value="leaving for office",
            username="alice",
        )

        self.assertFalse(db.delete_reminder_by_id(reminder_id, username="bob"))
        self.assertTrue(db.delete_reminder_by_id(reminder_id, username="alice"))

    def test_due_time_reminders_are_scoped_to_assignee(self):
        due_id = db.insert_reminder(
            item="medication",
            reason=None,
            trigger_type="time",
            trigger_value="12 pm",
            username="alice",
            family_id=1,
            assigned_to_username="alice",
        )
        db.insert_reminder(
            item="late snack",
            reason=None,
            trigger_type="time",
            trigger_value="11 pm",
            username="alice",
            family_id=1,
            assigned_to_username="alice",
        )
        db.insert_reminder(
            item="dad medication",
            reason=None,
            trigger_type="time",
            trigger_value="12 pm",
            username="alice",
            family_id=1,
            assigned_to_username="dad",
        )

        due = db.get_due_time_reminders(
            username="alice",
            family_id=1,
            now=datetime(2026, 5, 30, 12, 5),
        )

        self.assertEqual([reminder["id"] for reminder in due], [due_id])

    def test_query_reminder_by_item_finds_existing_time_reminder(self):
        db.insert_reminder(
            item="medicine",
            reason="next bedtime",
            trigger_type="time",
            trigger_value="12 pm",
            username="alice",
            assigned_to_username="alice",
        )

        result = handle_query_reminder(
            {"object": "medication", "trigger": {"type": None, "value": None}},
            username="alice",
        )
        reply = format_query_reminder_response(result)

        self.assertEqual([reminder["item"] for reminder in result["reminders"]], ["medicine"])
        self.assertIn("Your reminders for medication:", reply)
        self.assertIn("12 pm", reply)


if __name__ == "__main__":
    unittest.main()
