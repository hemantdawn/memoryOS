from typing import Dict, Any, Optional
from datetime import datetime
from app.config import STALE_DAYS


def generate_response(handler_result: Dict[str, Any], intent: str) -> str:
    if not handler_result.get("success"):
        if handler_result.get("requires_duplicate_confirmation"):
            return format_duplicate_location_confirmation(handler_result)
        if handler_result.get("requires_similar_confirmation"):
            return format_similar_location_confirmation(handler_result)
        if handler_result.get("requires_task_confirmation"):
            return format_task_confirmation(handler_result)
        if handler_result.get("requires_clarification"):
            return "I'm not sure what you mean. Could you rephrase that?"
        error = handler_result.get("error", "Unknown error")
        return f"Error: {error}"

    if intent == "STORE_LOCATION":
        return format_store_location_response(handler_result)
    elif intent == "QUERY_LOCATION":
        return format_query_location_response(handler_result)
    elif intent == "QUERY_OBJECTS_IN_LOCATION":
        return format_query_objects_in_location_response(handler_result)
    elif intent == "STORE_REMINDER":
        return format_store_reminder_response(handler_result)
    elif intent == "QUERY_REMINDER":
        return format_query_reminder_response(handler_result)
    elif intent == "UPDATE":
        return format_update_response(handler_result)
    elif intent == "DELETE":
        return format_delete_response(handler_result)
    else:
        return "Done."


def format_store_location_response(result: Dict[str, Any]) -> str:
    items = result.get("items") or [result.get("object", "item")]
    if result.get("updated_existing"):
        updated_items = result.get("updated_items") or items
        return f"Updated the saved location for {', '.join(updated_items)}."
    if len(items) == 1:
        return f"Got it. I've stored that your {items[0]} has been placed."
    return f"Got it. I've stored {len(items)} items there: {', '.join(items)}."


def format_duplicate_location_confirmation(result: Dict[str, Any]) -> str:
    object_name = result.get("object", "item")
    existing = result.get("existing_memory", {})
    existing_location = existing.get("location_path") or "somewhere"
    new_location = result.get("new_location_path") or "the new location"

    return (
        f"I already have {object_name} stored in {existing_location}. "
        f"Do you want to update it to {new_location}, or save this as a different document? "
        "Reply with 'update it' or 'save as <document name>'."
    )


def format_similar_location_confirmation(result: Dict[str, Any]) -> str:
    object_name = result.get("object", "item")
    new_location = result.get("new_location_path") or "the new location"
    similar_memories = result.get("similar_memories", [])

    lines = [
        f"I found similar documents before saving {object_name} in {new_location}:"
    ]
    for index, memory in enumerate(similar_memories, start=1):
        location = memory.get("location_path") or "somewhere"
        lines.append(f"{index}. {memory['object_name']} in {location}")

    lines.append("Reply with 'update 1', 'save as new', or 'save as <document name>'.")
    return "\n".join(lines)


def format_task_confirmation(result: Dict[str, Any]) -> str:
    item = result.get("item", "item")
    assignee = result.get("assigned_to_username") or "someone"
    similar_tasks = result.get("similar_tasks", [])
    lines = [f"I found a similar family task before assigning {item} to {assignee}:"]
    for index, task in enumerate(similar_tasks, start=1):
        owner = task.get("assigned_to_username") or task.get("username") or "someone"
        trigger = f" for {task['trigger_value']}" if task.get("trigger_value") else ""
        lines.append(f"{index}. {owner}: {task['item']}{trigger}")
    lines.append("Reply with 'keep both' to save this too, or 'reassign task' to move the existing task.")
    return "\n".join(lines)


def format_query_location_response(result: Dict[str, Any]) -> str:
    if not result.get("found"):
        object_name = result.get("object", "item")
        return f"I couldn't find any record of where your {object_name} is stored."

    results = result.get("results", [])
    if not results:
        return "I couldn't find that item."

    top = results[0]
    object_name = top["object_name"]
    location_chain = top.get("location_chain", [])
    place_name = top.get("place_name", "somewhere")
    context_note = top.get("context_note")
    last_confirmed = top.get("last_confirmed_at", "")

    location = " > ".join(location_chain) if location_chain else place_name

    response = f"Your {object_name} is in {location}."

    if context_note:
        response += f" Note: {context_note}."

    staleness_msg = check_staleness(last_confirmed)
    if staleness_msg:
        response += f" {staleness_msg}"

    if len(results) > 1:
        response += f" (Found {len(results)} possible matches)"

    return response


def format_query_objects_in_location_response(result: Dict[str, Any]) -> str:
    location = result.get("location", "that location")
    results = result.get("results", [])

    if not results:
        return f"I couldn't find any items stored in {location}."

    lines = [f"In {location}, I found:"]
    for item in results:
        line = f"- {item['object_name']}"
        if item.get("context_note"):
            line += f" ({item['context_note']})"
        lines.append(line)

    return "\n".join(lines)


def format_store_reminder_response(result: Dict[str, Any]) -> str:
    items = result.get("items") or [result.get("item", "item")]
    trigger_value = result.get("trigger_value")
    duration_prompt = ""
    if result.get("requires_duration_confirmation"):
        duration_prompt = "\nHow long should I keep this reminder? Reply with 'once', 'forever', 'for 7 days', or 'until 30 May'."

    if len(items) == 1:
        if trigger_value:
            return f"Added a reminder for {trigger_value}: {items[0]}.{duration_prompt}"
        return f"Added to your reminders: {items[0]}.{duration_prompt}"

    item_list = ", ".join(items)
    if trigger_value:
        return f"Added {len(items)} reminders for {trigger_value}: {item_list}.{duration_prompt}"
    return f"Added {len(items)} reminders: {item_list}.{duration_prompt}"


def format_query_reminder_response(result: Dict[str, Any]) -> str:
    reminders = result.get("reminders", [])
    trigger_value = result.get("trigger_value")
    object_name = result.get("object")
    current_username = result.get("current_username")

    if not reminders:
        if trigger_value:
            return f"I couldn't find any reminders for {trigger_value}."
        if object_name:
            return f"I couldn't find any reminders for {object_name}."
        return "You have no pending reminders."

    if trigger_value:
        lines = [f"For {trigger_value}, remember to carry:"]
        for reminder in reminders:
            lines.append(f"- {format_reminder_line_for_user(reminder, current_username)}")
        return "\n".join(lines)

    lines = [f"Your reminders for {object_name}:"] if object_name else ["Your reminders:"]
    for r in reminders:
        item = r["item"]
        reason = r.get("reason", "")
        trigger = r.get("trigger_value", "")

        line = f"- {format_reminder_line_for_user(r, current_username)}"
        if reason:
            line += f" ({reason})"
        if trigger:
            line += f" - {trigger}"
        lines.append(line)

    return "\n".join(lines)


def format_reminder_line_for_user(reminder: Dict[str, Any], current_username: Optional[str]) -> str:
    item = reminder["item"]
    creator = reminder.get("username")
    assignee = reminder.get("assigned_to_username") or creator

    if current_username and assignee == current_username:
        return f"You need to {item}"
    if current_username and creator == current_username and assignee and assignee != current_username:
        return f"You asked {assignee} to {item}"
    if assignee:
        return f"{assignee} has a reminder to {item}"
    return item


def format_update_response(result: Dict[str, Any]) -> str:
    object_name = result.get("object", "item")
    return f"Updated location for {object_name}."


def format_delete_response(result: Dict[str, Any]) -> str:
    object_name = result.get("object", "item")
    return f"Removed {object_name} from your memory."


def check_staleness(last_confirmed_at: str) -> Optional[str]:
    if not last_confirmed_at:
        return None

    try:
        last_date = datetime.fromisoformat(last_confirmed_at.replace("Z", "+00:00"))
        now = datetime.now(last_date.tzinfo) if last_date.tzinfo else datetime.now()
        days_since = (now - last_date).days

        if days_since > STALE_DAYS:
            return f"(Note: this was stored {days_since} days ago — confirm it's still there)"
    except Exception:
        pass

    return None
