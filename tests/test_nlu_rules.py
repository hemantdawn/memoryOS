#!/usr/bin/env python3
"""Offline tests for NLU guardrails."""

import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent.nlu import (
    extract_intent,
    extract_with_rules,
    infer_ambiguous_time_trigger,
    normalize_extraction,
    split_location_phrase,
)


class RuleBasedExtractionTests(unittest.TestCase):
    def test_query_location_stays_query(self):
        extracted = extract_with_rules("Where is my passport?")

        self.assertIsNotNone(extracted)
        self.assertEqual(extracted["intent"], "QUERY_LOCATION")
        self.assertEqual(extracted["object"], "passport")
        self.assertEqual(extracted["location_chain"], [])
        self.assertEqual(extracted["trigger"], {"type": None, "value": None})

    def test_query_objects_in_location_extracts_location(self):
        extracted = extract_with_rules("what are the things kept in my first floor living room drawer")

        self.assertIsNotNone(extracted)
        self.assertEqual(extracted["intent"], "QUERY_OBJECTS_IN_LOCATION")
        self.assertIsNone(extracted["object"])
        self.assertEqual(extracted["location_chain"], ["first floor living room drawer"])
        self.assertEqual(extracted["trigger"], {"type": None, "value": None})

    def test_query_objects_in_location_supports_shorter_phrases(self):
        examples = [
            ("what is in my drawer", "drawer"),
            ("list documents in the livingroom drawer", "livingroom drawer"),
            ("which items do i have inside my sister's almirah", "sister's almirah"),
        ]

        for text, location in examples:
            with self.subTest(text=text):
                extracted = extract_with_rules(text)

                self.assertIsNotNone(extracted)
                self.assertEqual(extracted["intent"], "QUERY_OBJECTS_IN_LOCATION")
                self.assertEqual(extracted["location_chain"], [location])

    def test_query_reminder_clears_object(self):
        extracted = extract_with_rules("What do I need to buy?")

        self.assertIsNotNone(extracted)
        self.assertEqual(extracted["intent"], "QUERY_REMINDER")
        self.assertIsNone(extracted["object"])
        self.assertEqual(extracted["location_chain"], [])

    def test_store_reminder_detected_without_ollama(self):
        extracted = extract_with_rules("Coffee powder is almost over, remind me to buy it")

        self.assertIsNotNone(extracted)
        self.assertEqual(extracted["intent"], "STORE_REMINDER")
        self.assertEqual(extracted["object"].lower(), "coffee powder")
        self.assertEqual(extracted["location_chain"], [])

    def test_event_reminder_splits_items(self):
        extracted = extract_with_rules(
            "before leaving for office remind me to take my helmet, bike keys, id card"
        )

        self.assertIsNotNone(extracted)
        self.assertEqual(extracted["intent"], "STORE_REMINDER")
        self.assertEqual(extracted["trigger"], {"type": "event", "value": "leaving for office"})
        self.assertEqual(extracted["items"], ["helmet", "bike keys", "id card"])
        self.assertEqual(extracted["object"], "helmet")

    def test_whenever_event_reminder_splits_items(self):
        extracted = extract_with_rules(
            "whenever i am leaving for office remind me to take helmet, bike keys."
        )

        self.assertIsNotNone(extracted)
        self.assertEqual(extracted["intent"], "STORE_REMINDER")
        self.assertEqual(extracted["trigger"], {"type": "event", "value": "leaving for office"})
        self.assertEqual(extracted["items"], ["helmet", "bike keys"])
        self.assertEqual(extracted["object"], "helmet")

    def test_reverse_event_reminder_extracts_trigger(self):
        extracted = extract_with_rules(
            "remind me to carry protein powder before going to gym"
        )

        self.assertIsNotNone(extracted)
        self.assertEqual(extracted["intent"], "STORE_REMINDER")
        self.assertEqual(extracted["trigger"], {"type": "event", "value": "going to gym"})
        self.assertEqual(extracted["items"], ["protein powder"])
        self.assertEqual(extracted["object"], "protein powder")

    def test_reverse_event_reminder_accepts_missing_me(self):
        extracted = extract_with_rules(
            "remind to take protein powder before leaving for gym"
        )

        self.assertIsNotNone(extracted)
        self.assertEqual(extracted["intent"], "STORE_REMINDER")
        self.assertEqual(extracted["trigger"], {"type": "event", "value": "going to gym"})
        self.assertEqual(extracted["items"], ["protein powder"])
        self.assertEqual(extracted["object"], "protein powder")

    def test_reverse_event_reminder_accepts_by_whenever(self):
        extracted = extract_with_rules(
            "remind me to carry protein powder by whenever I am going to gym"
        )

        self.assertIsNotNone(extracted)
        self.assertEqual(extracted["intent"], "STORE_REMINDER")
        self.assertEqual(extracted["trigger"], {"type": "event", "value": "going to gym"})
        self.assertEqual(extracted["items"], ["protein powder"])
        self.assertEqual(extracted["object"], "protein powder")

    def test_home_event_query_can_be_short_question(self):
        extracted = extract_with_rules("I am leaving for home what should I carry?")

        self.assertIsNotNone(extracted)
        self.assertEqual(extracted["intent"], "QUERY_REMINDER")
        self.assertEqual(extracted["trigger"], {"type": "event", "value": "leaving for home"})

    def test_home_event_check_in_queries_reminders(self):
        extracted = extract_with_rules("I am leaving for home")

        self.assertIsNotNone(extracted)
        self.assertEqual(extracted["intent"], "QUERY_REMINDER")
        self.assertEqual(extracted["trigger"], {"type": "event", "value": "leaving for home"})

    def test_event_reminder_query_uses_trigger(self):
        extracted = extract_with_rules(
            "i am leaving for office what are the things i should carry"
        )

        self.assertIsNotNone(extracted)
        self.assertEqual(extracted["intent"], "QUERY_REMINDER")
        self.assertEqual(extracted["trigger"], {"type": "event", "value": "leaving for office"})
        self.assertIsNone(extracted["object"])

    def test_store_location_detected_without_ollama(self):
        extracted = extract_with_rules("I kept my passport in the grey drawer under the TV")

        self.assertIsNotNone(extracted)
        self.assertEqual(extracted["intent"], "STORE_LOCATION")
        self.assertEqual(extracted["object"], "passport")
        self.assertEqual(extracted["location_chain"], ["grey drawer under the TV"])

    def test_store_location_splits_multiple_objects(self):
        extracted = extract_with_rules(
            "my 12th markscard, 12th migration is in a blue colour file which is in my sister's almirah"
        )

        self.assertIsNotNone(extracted)
        self.assertEqual(extracted["intent"], "STORE_LOCATION")
        self.assertEqual(extracted["object"], "12th markscard")
        self.assertEqual(extracted["items"], ["12th markscard", "12th migration"])
        self.assertEqual(extracted["location_chain"], ["blue colour file", "sister's almirah"])

    def test_imperative_store_location_detected(self):
        extracted = extract_with_rules("Put the charger on the study table")

        self.assertIsNotNone(extracted)
        self.assertEqual(extracted["intent"], "STORE_LOCATION")
        self.assertEqual(extracted["object"], "charger")
        self.assertEqual(extracted["location_chain"], ["study table"])

    def test_delete_rule_detected(self):
        extracted = extract_with_rules("Remove passport from my list, I know where it is")

        self.assertIsNotNone(extracted)
        self.assertEqual(extracted["intent"], "DELETE")
        self.assertEqual(extracted["object"], "passport")

    def test_forced_query_location_mode_uses_short_object(self):
        extracted, error = extract_intent("passport", forced_intent="QUERY_LOCATION")

        self.assertIsNone(error)
        self.assertIsNotNone(extracted)
        self.assertEqual(extracted["intent"], "QUERY_LOCATION")
        self.assertEqual(extracted["object"], "passport")
        self.assertEqual(extracted["location_chain"], [])

    def test_forced_store_location_mode_uses_plain_phrase(self):
        extracted, error = extract_intent("passport in grey drawer", forced_intent="STORE_LOCATION")

        self.assertIsNone(error)
        self.assertIsNotNone(extracted)
        self.assertEqual(extracted["intent"], "STORE_LOCATION")
        self.assertEqual(extracted["object"], "passport")
        self.assertEqual(extracted["location_chain"], ["grey drawer"])

    def test_have_kept_phrase_is_treated_as_store_location(self):
        extracted, error = extract_intent("i have kept my 10th marksheet in 1st floor living room first drawer")

        self.assertIsNone(error)
        self.assertIsNotNone(extracted)
        self.assertEqual(extracted["intent"], "STORE_LOCATION")
        self.assertEqual(extracted["object"], "10th marksheet")
        self.assertEqual(extracted["location_chain"], ["1st floor living room first drawer"])

    def test_explicit_separator_creates_nested_chain(self):
        chain = split_location_phrase("file > red colour bag > wardrobe > bedroom")
        self.assertEqual(chain, ["file", "red colour bag", "wardrobe", "bedroom"])

    def test_normalize_query_location_strips_invented_fields(self):
        normalized = normalize_extraction({
            "intent": "QUERY_LOCATION",
            "object": "passport",
            "location_chain": ["living room", "top shelf"],
            "context_note": "made up",
            "trigger": {"type": "event", "value": "next grocery trip"},
            "confidence": 0.98,
        })

        self.assertEqual(normalized["intent"], "QUERY_LOCATION")
        self.assertEqual(normalized["object"], "passport")
        self.assertEqual(normalized["location_chain"], [])
        self.assertIsNone(normalized["context_note"])
        self.assertEqual(normalized["trigger"], {"type": None, "value": None})

    def test_normalize_preserves_owner_specific_document(self):
        normalized = normalize_extraction({
            "intent": "STORE_LOCATION",
            "object": "passport",
            "owner": "mom",
            "object_type": "passport",
            "location_chain": ["locker"],
            "context_note": None,
            "trigger": {"type": None, "value": None},
            "confidence": 0.95,
        })

        self.assertEqual(normalized["intent"], "STORE_LOCATION")
        self.assertEqual(normalized["object"], "mom's passport")
        self.assertEqual(normalized["location_chain"], ["locker"])

    def test_home_event_query_can_use_short_carry_wording(self):
        extracted, error = extract_intent("I am leaving for home what should I carry")

        self.assertIsNone(error)
        self.assertIsNotNone(extracted)
        self.assertEqual(extracted["intent"], "QUERY_REMINDER")
        self.assertEqual(extracted["trigger"], {"type": "event", "value": "leaving for home"})

    def test_home_event_check_in_queries_reminders(self):
        extracted, error = extract_intent("I am leaving for home")

        self.assertIsNone(error)
        self.assertIsNotNone(extracted)
        self.assertEqual(extracted["intent"], "QUERY_REMINDER")
        self.assertEqual(extracted["trigger"], {"type": "event", "value": "leaving for home"})

    def test_time_based_take_reminder_does_not_need_llm(self):
        extracted, error = extract_intent("remind me to take my medication at 12")

        self.assertIsNone(error)
        self.assertIsNotNone(extracted)
        self.assertEqual(extracted["intent"], "STORE_REMINDER")
        self.assertEqual(extracted["object"], "medication")
        self.assertEqual(extracted["items"], ["medication"])
        self.assertRegex(extracted["trigger"]["value"], r"^12 (am|pm)$")
        self.assertIsNone(extracted["context_note"])

    def test_after_event_reminder_missing_me_does_not_need_llm(self):
        extracted, error = extract_intent("remind to study after coming from office")

        self.assertIsNone(error)
        self.assertIsNotNone(extracted)
        self.assertEqual(extracted["intent"], "STORE_REMINDER")
        self.assertEqual(extracted["object"], "study")
        self.assertEqual(extracted["items"], ["study"])
        self.assertEqual(extracted["trigger"], {"type": "event", "value": "coming from office"})
        self.assertEqual(extracted["context_note"], "after event")

    def test_medication_time_question_queries_existing_reminders(self):
        extracted, error = extract_intent("when i have to take to my medication")

        self.assertIsNone(error)
        self.assertIsNotNone(extracted)
        self.assertEqual(extracted["intent"], "QUERY_REMINDER")
        self.assertEqual(extracted["object"], "medication")
        self.assertEqual(extracted["trigger"], {"type": None, "value": None})

    def test_ambiguous_time_infers_next_am_or_pm(self):
        self.assertEqual(
            infer_ambiguous_time_trigger("12", now=datetime(2026, 5, 30, 9, 0)),
            "12 pm",
        )
        self.assertEqual(
            infer_ambiguous_time_trigger("12", now=datetime(2026, 5, 30, 21, 0)),
            "12 am",
        )
        self.assertEqual(
            infer_ambiguous_time_trigger("6:30", now=datetime(2026, 5, 30, 15, 0)),
            "6:30 pm",
        )
        self.assertEqual(
            infer_ambiguous_time_trigger("6:30 pm", now=datetime(2026, 5, 30, 21, 0)),
            "6:30 pm",
        )


if __name__ == "__main__":
    unittest.main()
