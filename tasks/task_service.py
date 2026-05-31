"""Reminder/task service facade."""

from typing import Any, Dict, Optional

from app.handlers import handle_query_reminder, handle_store_reminder
from app import database as db


def create_task(extracted: Dict[str, Any], raw_text: str, username: Optional[str] = None,
                family_id: Optional[int] = None) -> Dict[str, Any]:
    return handle_store_reminder(extracted, raw_text, username=username, family_id=family_id)


def query_tasks(extracted: Dict[str, Any], username: Optional[str] = None,
                family_id: Optional[int] = None) -> Dict[str, Any]:
    return handle_query_reminder(extracted, username=username, family_id=family_id)


def complete_task(reminder_id: int, username: Optional[str] = None,
                  family_id: Optional[int] = None) -> None:
    db.mark_reminders_done([reminder_id], username=username, family_id=family_id)
