#!/usr/bin/env python3
"""Tests for reminder duration follow-up parsing."""

import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.main import parse_reminder_duration


class ReminderDurationTests(unittest.TestCase):
    def test_parses_forever(self):
        self.assertEqual(
            parse_reminder_duration("keep forever"),
            {"scope": "recurring", "expires_at": None},
        )

    def test_parses_once(self):
        self.assertEqual(
            parse_reminder_duration("just once"),
            {"scope": "once", "expires_at": None},
        )

    def test_parses_days(self):
        result = parse_reminder_duration(
            "for 7 days",
            now=datetime(2026, 5, 20, 10, 30, 0, tzinfo=timezone.utc),
        )

        self.assertEqual(result["scope"], "until_date")
        self.assertEqual(result["expires_at"], "2026-05-27 10:30:00")

    def test_parses_iso_until_date(self):
        self.assertEqual(
            parse_reminder_duration(
                "until 2026-05-30",
                now=datetime(2026, 5, 20, tzinfo=timezone.utc),
            ),
            {"scope": "until_date", "expires_at": "2026-05-30 23:59:59"},
        )

    def test_parses_tomorrow(self):
        self.assertEqual(
            parse_reminder_duration(
                "until tomorrow",
                now=datetime(2026, 5, 20, 10, 30, 0, tzinfo=timezone.utc),
            ),
            {"scope": "until_date", "expires_at": "2026-05-21 23:59:59"},
        )

    def test_parses_day_month_without_year(self):
        self.assertEqual(
            parse_reminder_duration(
                "until 30 May",
                now=datetime(2026, 5, 20, tzinfo=timezone.utc),
            ),
            {"scope": "until_date", "expires_at": "2026-05-30 23:59:59"},
        )

    def test_parses_month_day_without_year(self):
        self.assertEqual(
            parse_reminder_duration(
                "till May 30",
                now=datetime(2026, 5, 20, tzinfo=timezone.utc),
            ),
            {"scope": "until_date", "expires_at": "2026-05-30 23:59:59"},
        )

    def test_rolls_month_day_to_next_year_if_date_has_passed(self):
        self.assertEqual(
            parse_reminder_duration(
                "until 1 May",
                now=datetime(2026, 5, 20, tzinfo=timezone.utc),
            ),
            {"scope": "until_date", "expires_at": "2027-05-01 23:59:59"},
        )

    def test_rejects_unclear_duration(self):
        self.assertIsNone(parse_reminder_duration("later maybe"))


if __name__ == "__main__":
    unittest.main()
