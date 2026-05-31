import re
from typing import Dict, Any, Optional
from app import database as db


def handle_store_location(
    extracted: Dict[str, Any],
    raw_utterance: str,
    confirm_duplicate_update: bool = False,
    skip_similar_confirmation: bool = False,
    username: Optional[str] = None,
    family_id: Optional[int] = None,
) -> Dict[str, Any]:
    object_name = extracted.get("object")
    items = extracted.get("items") or ([object_name] if object_name else [])
    location_chain = extracted.get("location_chain", [])
    context_note = extracted.get("context_note")
    confidence = extracted.get("confidence", 1.0)

    if not items:
        return {"success": False, "error": "No object specified"}

    existing_by_item = {
        item: db.get_active_memory_by_object(item, username=username, family_id=family_id)
        for item in items
    }
    duplicate_item = next((item for item, existing in existing_by_item.items() if existing), None)

    if duplicate_item and not confirm_duplicate_update:
        return {
            "success": False,
            "requires_duplicate_confirmation": True,
            "object": duplicate_item,
            "existing_memory": existing_by_item[duplicate_item],
            "new_location_chain": location_chain,
            "new_location_path": " > ".join(location_chain),
        }

    if not confirm_duplicate_update and not skip_similar_confirmation:
        for item in items:
            similar_memories = db.find_similar_memories(item, username=username, family_id=family_id)
            if similar_memories:
                return {
                    "success": False,
                    "requires_similar_confirmation": True,
                    "object": item,
                    "similar_memories": similar_memories,
                    "new_location_chain": location_chain,
                    "new_location_path": " > ".join(location_chain),
                }

    memory_ids = []
    updated_items = []
    for item in items:
        result = db.upsert_memory(
            object_name=item,
            location_chain=location_chain,
            context_note=context_note,
            confidence=confidence,
            raw_utterance=raw_utterance,
            username=username,
            family_id=family_id,
            visibility="shared" if family_id is not None else "private",
        )
        memory_ids.append(result["memory_id"])
        if existing_by_item.get(item):
            updated_items.append(item)

    return {
        "success": True,
        "memory_id": memory_ids[0],
        "memory_ids": memory_ids,
        "object": items[0],
        "items": items,
        "updated_existing": bool(updated_items),
        "updated_items": updated_items,
    }


def handle_query_location(extracted: Dict[str, Any], username: Optional[str] = None,
                          family_id: Optional[int] = None) -> Dict[str, Any]:
    object_name = extracted.get("object")

    if not object_name:
        return {"success": False, "error": "No object specified in query"}

    results = db.search_object(object_name, username=username, family_id=family_id)

    if not results:
        return {"success": True, "found": False, "object": object_name}

    return {"success": True, "found": True, "results": results}


def handle_query_objects_in_location(extracted: Dict[str, Any], username: Optional[str] = None,
                                     family_id: Optional[int] = None) -> Dict[str, Any]:
    location_chain = extracted.get("location_chain", [])
    location_query = " ".join(location_chain)

    if not location_query:
        return {"success": False, "error": "No location specified in query"}

    results = db.search_objects_by_location(location_query, username=username, family_id=family_id)

    return {
        "success": True,
        "found": bool(results),
        "location": location_query,
        "results": results,
    }


def handle_store_reminder(extracted: Dict[str, Any], raw_utterance: str,
                          username: Optional[str] = None, family_id: Optional[int] = None,
                          assigned_to_username: Optional[str] = None,
                          skip_task_confirmation: bool = False) -> Dict[str, Any]:
    object_name = extracted.get("object")
    items = extracted.get("items") or ([object_name] if object_name else [])
    context_note = extracted.get("context_note")
    trigger = extracted.get("trigger", {})

    if not items:
        return {"success": False, "error": "No item specified for reminder"}

    assigned_to_username = assigned_to_username or infer_assignee(raw_utterance, username, family_id)
    trigger_value = trigger.get("value")

    if not skip_task_confirmation:
        for item in items:
            similar_tasks = db.find_similar_active_reminders(
                item,
                family_id=family_id,
                trigger_value=trigger_value,
                exclude_assignee=assigned_to_username,
            )
            if similar_tasks:
                return {
                    "success": False,
                    "requires_task_confirmation": True,
                    "item": item,
                    "items": items,
                    "assigned_to_username": assigned_to_username,
                    "similar_tasks": similar_tasks,
                    "trigger_value": trigger_value,
                }

    reminder_ids = []
    for item in items:
        reminder_ids.append(
            db.insert_reminder(
                item=item,
                reason=context_note,
                trigger_type=trigger.get("type"),
                trigger_value=trigger_value,
                username=username,
                family_id=family_id,
                assigned_to_username=assigned_to_username,
            )
        )

    return {
        "success": True,
        "reminder_id": reminder_ids[0],
        "reminder_ids": reminder_ids,
        "item": items[0],
        "items": items,
        "trigger_type": trigger.get("type"),
        "trigger_value": trigger_value,
        "assigned_to_username": assigned_to_username,
        "requires_duration_confirmation": trigger.get("type") == "event",
    }


def handle_query_reminder(extracted: Dict[str, Any], username: Optional[str] = None,
                          family_id: Optional[int] = None) -> Dict[str, Any]:
    trigger = extracted.get("trigger", {})
    trigger_type = trigger.get("type")
    trigger_value = trigger.get("value")
    object_name = extracted.get("object")

    if trigger_type or trigger_value:
        reminders = db.get_reminders_filtered(
            trigger_type=trigger_type,
            trigger_value=trigger_value,
            username=username,
            family_id=family_id,
        )
        reminder_ids = [reminder["id"] for reminder in reminders]
        once_ids = [reminder["id"] for reminder in reminders if reminder.get("scope") == "once"]
        db.touch_reminders_triggered(reminder_ids, username=username, family_id=family_id)
        db.mark_reminders_done(once_ids, username=username, family_id=family_id)
    elif object_name:
        reminders = [
            result["record"]
            for result in db.semantic_search(object_name, username=username, family_id=family_id)
            if result.get("type") == "reminder"
        ]
    else:
        reminders = db.get_reminders(username=username, family_id=family_id)

    return {
        "success": True,
        "reminders": reminders,
        "trigger_type": trigger_type,
        "trigger_value": trigger_value,
        "object": object_name,
        "current_username": username,
    }


def handle_update(extracted: Dict[str, Any], raw_utterance: str,
                  username: Optional[str] = None, family_id: Optional[int] = None) -> Dict[str, Any]:
    object_name = extracted.get("object")
    location_chain = extracted.get("location_chain", [])

    if not object_name:
        return {"success": False, "error": "No object specified for update"}

    result = db.update_memory(object_name, location_chain, raw_utterance, username=username, family_id=family_id)

    if "error" in result:
        return {"success": False, "error": result["error"]}

    return {"success": True, "memory_id": result["memory_id"], "object": object_name}


def handle_delete(extracted: Dict[str, Any], raw_utterance: Optional[str] = None,
                  username: Optional[str] = None, family_id: Optional[int] = None) -> Dict[str, Any]:
    object_name = extracted.get("object")

    if not object_name:
        return {"success": False, "error": "No object specified for deletion"}

    deleted = db.deactivate_memory(object_name, raw_utterance, username=username, family_id=family_id)

    if not deleted:
        return {"success": False, "error": "Object not found"}

    return {"success": True, "object": object_name}


def infer_assignee(raw_utterance: str, username: Optional[str], family_id: Optional[int]) -> Optional[str]:
    cleaned = raw_utterance.strip()
    match = re.match(r"^remind\s+(?P<assignee>.+?)\s+to\s+", cleaned, flags=re.IGNORECASE)
    if not match:
        return username
    assignee_text = match.group("assignee").strip().lower()
    if assignee_text in {"me", "myself"}:
        return username
    member = db.find_family_member(assignee_text, family_id)
    return member["username"] if member else assignee_text


def handle_unknown(extracted: Dict[str, Any]) -> Dict[str, Any]:
    return {"success": False, "error": "Unknown intent", "requires_clarification": True}
