import json
import re
import httpx
from datetime import datetime
from typing import Dict, Any, List, Optional, Tuple
from app.config import OLLAMA_MODEL, OLLAMA_BASE_URL
from agent.prompts import SYSTEM_PROMPT, RETRY_PROMPT

VALID_INTENTS = {
    "STORE_LOCATION",
    "STORE_REMINDER",
    "QUERY_LOCATION",
    "QUERY_OBJECTS_IN_LOCATION",
    "QUERY_REMINDER",
    "UPDATE",
    "DELETE",
    "UNKNOWN",
}

EMPTY_TRIGGER = {"type": None, "value": None}


def _empty_extraction(intent: str = "UNKNOWN", confidence: float = 0.0) -> Dict[str, Any]:
    return {
        "intent": intent,
        "object": None,
        "location_chain": [],
        "context_note": None,
        "trigger": dict(EMPTY_TRIGGER),
        "confidence": confidence,
    }


def _clean_text(value: Optional[str]) -> Optional[str]:
    if not isinstance(value, str):
        return None

    cleaned = re.sub(r"\s+", " ", value).strip(" \t\r\n.,!?")
    return cleaned or None


def _clean_object(value: Optional[str]) -> Optional[str]:
    cleaned = _clean_text(value)
    if cleaned is None:
        return None

    cleaned = re.sub(r"^(?:my|the|a|an)\s+", "", cleaned, flags=re.IGNORECASE)
    return cleaned or None


def _clean_location(value: Optional[str]) -> Optional[str]:
    cleaned = _clean_text(value)
    if cleaned is None:
        return None

    cleaned = re.sub(r"^(?:my|the|a|an)\s+", "", cleaned, flags=re.IGNORECASE)
    return cleaned or None


def split_location_phrase(value: Optional[str]) -> List[str]:
    cleaned = _clean_text(value)
    if cleaned is None:
        return []

    normalized = re.sub(
        r"\b(?:which|that)\s+is\s+(?:inside|in|within)\b",
        ">",
        cleaned,
        flags=re.IGNORECASE,
    )

    if ">" in normalized:
        return [
            part
            for part in (_clean_location(piece) for piece in normalized.split(">"))
            if part
        ]

    if "," in normalized:
        return [
            part
            for part in (_clean_location(piece) for piece in normalized.split(","))
            if part
        ]

    return [_clean_location(normalized)] if _clean_location(normalized) else []


def normalize_event_trigger(value: Optional[str]) -> Optional[str]:
    cleaned = _clean_text(value)
    if cleaned is None:
        return None

    lowered = cleaned.lower()
    lowered = re.sub(r"^(?:before|after|when|whenever|while|if)\s+", "", lowered)
    lowered = re.sub(r"^(?:i am|i'm|im)\s+", "", lowered)

    # Normalize common events to canonical forms
    # "leaving for office" / "going to office" → "leaving for office"
    office_return_match = re.search(
        r"\b(?:com(?:e|ing)|comming|return(?:ing)?)\s+from\s+office\b",
        lowered,
    )
    if office_return_match:
        return "coming from office"

    office_match = re.search(
        r"\b(?:leav(?:e|ing)|liv(?:e|ing)|go(?:ing)?)\s+(?:for|to)\s+office\b",
        lowered,
    )
    if office_match:
        return "leaving for office"

    # "going to gym" / "leaving for gym" → "going to gym"
    gym_match = re.search(
        r"\b(?:leav(?:e|ing)|liv(?:e|ing)|go(?:ing)?)\s+(?:for|to)\s+gym\b",
        lowered,
    )
    if gym_match:
        return "going to gym"

    if re.search(r"\b(?:next\s+)?workout\b", lowered):
        return "going to gym"

    # "going to class" / "leaving for class" → "going to class"
    class_match = re.search(
        r"\b(?:leav(?:e|ing)|liv(?:e|ing)|go(?:ing)?)\s+(?:for|to)\s+class\b",
        lowered,
    )
    if class_match:
        return "going to class"

    # "going to work" / "leaving for work" → "leaving for work"
    work_match = re.search(
        r"\b(?:leav(?:e|ing)|liv(?:e|ing)|go(?:ing)?)\s+(?:for|to)\s+work\b",
        lowered,
    )
    if work_match:
        return "leaving for work"

    home_match = re.search(
        r"\b(?:leav(?:e|ing)|liv(?:e|ing)|go(?:ing)?|com(?:e|ing))\s+(?:for|to)\s+home\b",
        lowered,
    )
    if home_match:
        return "leaving for home"

    # "going to bed" → "going to bed"
    bed_match = re.search(
        r"\b(?:go(?:ing)?\s+)?(?:to\s+)?bed\b",
        lowered,
    )
    if bed_match:
        return "going to bed"

    # "going shopping" / "going to market" → "going shopping"
    shopping_match = re.search(
        r"\b(?:go(?:ing)?\s+)?(?:to\s+)?(?:shop(?:ping)?|market|grocery)\b",
        lowered,
    )
    if shopping_match:
        return "going shopping"

    # Default: return lowered (will be stored as-is)
    return lowered


def split_reminder_items(value: Optional[str]) -> List[str]:
    cleaned = _clean_text(value)
    if cleaned is None:
        return []

    normalized = re.sub(r"\s+(?:and|&)\s+", ", ", cleaned, flags=re.IGNORECASE)
    pieces = [piece.strip() for piece in normalized.split(",")]
    items: List[str] = []

    for piece in pieces:
        if not piece:
            continue
        piece = re.sub(
            r"^(?:to\s+)?(?:take|bring|carry|get|pick up|pick-up)\s+",
            "",
            piece,
            flags=re.IGNORECASE,
        )
        cleaned_item = _clean_object(piece)
        if cleaned_item:
            items.append(cleaned_item)

    return items


def split_location_objects(value: Optional[str]) -> List[str]:
    cleaned = _clean_text(value)
    if cleaned is None:
        return []

    normalized = re.sub(r"\s+(?:and|&)\s+", ", ", cleaned, flags=re.IGNORECASE)
    pieces = [piece.strip() for piece in normalized.split(",")]
    items: List[str] = []

    for piece in pieces:
        cleaned_item = _clean_object(piece)
        if cleaned_item:
            items.append(cleaned_item)

    return items


def infer_ambiguous_time_trigger(value: Optional[str], now: Optional[datetime] = None) -> Optional[str]:
    cleaned = _clean_text(value)
    if cleaned is None:
        return None

    lowered = cleaned.lower().replace(" ", "")
    explicit_match = re.match(r"^(?P<hour>\d{1,2})(?::(?P<minute>\d{2}))?(?P<period>am|pm)$", lowered)
    if explicit_match:
        hour = int(explicit_match.group("hour"))
        minute = explicit_match.group("minute")
        period = explicit_match.group("period")
        if not 1 <= hour <= 12:
            return cleaned
        return f"{hour}:{minute} {period}" if minute else f"{hour} {period}"

    ambiguous_match = re.match(r"^(?P<hour>\d{1,2})(?::(?P<minute>\d{2}))?$", lowered)
    if not ambiguous_match:
        return cleaned

    hour = int(ambiguous_match.group("hour"))
    minute = int(ambiguous_match.group("minute") or 0)
    if not 1 <= hour <= 12 or not 0 <= minute <= 59:
        return cleaned

    current = now or datetime.now()

    def to_24h(period: str) -> int:
        if period == "am":
            return 0 if hour == 12 else hour
        return 12 if hour == 12 else hour + 12

    am_candidate = current.replace(hour=to_24h("am"), minute=minute, second=0, microsecond=0)
    pm_candidate = current.replace(hour=to_24h("pm"), minute=minute, second=0, microsecond=0)

    if am_candidate > current:
        period = "am"
    elif pm_candidate > current:
        period = "pm"
    else:
        period = "am"

    label = f"{hour}:{minute:02d}" if ambiguous_match.group("minute") else str(hour)
    return f"{label} {period}"


def _coerce_confidence(value: Any, default: float = 0.7) -> float:
    if isinstance(value, (int, float)):
        return min(1.0, max(0.0, float(value)))
    return default


def _build_extraction(
    intent: str,
    confidence: float,
    object_name: Optional[str] = None,
    location_chain: Optional[List[str]] = None,
    context_note: Optional[str] = None,
    trigger_type: Optional[str] = None,
    trigger_value: Optional[str] = None,
) -> Dict[str, Any]:
    extraction = _empty_extraction(intent=intent, confidence=confidence)
    extraction["object"] = _clean_object(object_name)
    location_parts: List[str] = []
    for piece in location_chain or []:
        location_parts.extend(split_location_phrase(piece))
    extraction["location_chain"] = location_parts
    extraction["context_note"] = _clean_text(context_note)
    extraction["trigger"] = {
        "type": trigger_type if trigger_type in {"time", "event", "manual", None} else None,
        "value": _clean_text(trigger_value),
    }
    return extraction


def _normalize_for_intent(data: Dict[str, Any]) -> Dict[str, Any]:
    intent = data.get("intent", "UNKNOWN")

    if intent == "QUERY_LOCATION":
        data["location_chain"] = []
        data["context_note"] = None
        data["trigger"] = dict(EMPTY_TRIGGER)
    elif intent == "QUERY_OBJECTS_IN_LOCATION":
        data["object"] = None
        data["context_note"] = None
        data["trigger"] = dict(EMPTY_TRIGGER)
    elif intent == "QUERY_REMINDER":
        data["location_chain"] = []
        data["context_note"] = None
        trigger = data.get("trigger") or {}
        data["trigger"] = {
            "type": trigger.get("type") if trigger.get("type") in {"time", "event", "manual", None} else None,
            "value": normalize_event_trigger(trigger.get("value")) if trigger.get("value") else None,
        }
    elif intent == "STORE_REMINDER":
        data["location_chain"] = []
        data["trigger"] = {
            "type": (data.get("trigger") or {}).get("type") if (data.get("trigger") or {}).get("type") in {"time", "event", "manual", None} else None,
            "value": normalize_event_trigger((data.get("trigger") or {}).get("value")) if (data.get("trigger") or {}).get("value") else None,
        }
    elif intent == "DELETE":
        data["location_chain"] = []
        data["context_note"] = None
        data["trigger"] = dict(EMPTY_TRIGGER)

    return data


def normalize_extraction(data: Dict[str, Any]) -> Dict[str, Any]:
    intent = data.get("intent") if isinstance(data, dict) else None
    if intent not in VALID_INTENTS:
        intent = "UNKNOWN"

    object_name = data.get("object") if isinstance(data, dict) else None
    owner = data.get("owner") if isinstance(data, dict) else None
    object_type = data.get("object_type") if isinstance(data, dict) else None

    if isinstance(owner, str) and owner and owner.lower() not in {"self", "me", "my"}:
        owner_clean = _clean_object(owner)
        type_clean = _clean_object(object_type if isinstance(object_type, str) else object_name)
        if owner_clean and type_clean and not str(object_name or "").lower().startswith(owner_clean.lower()):
            object_name = f"{owner_clean}'s {type_clean}"

    normalized = _build_extraction(
        intent=intent,
        confidence=_coerce_confidence(data.get("confidence") if isinstance(data, dict) else None, default=0.0),
        object_name=object_name,
        location_chain=data.get("location_chain") if isinstance(data, dict) and isinstance(data.get("location_chain"), list) else [],
        context_note=data.get("context_note") if isinstance(data, dict) else None,
        trigger_type=(data.get("trigger") or {}).get("type") if isinstance(data, dict) and isinstance(data.get("trigger"), dict) else None,
        trigger_value=(data.get("trigger") or {}).get("value") if isinstance(data, dict) and isinstance(data.get("trigger"), dict) else None,
    )
    if isinstance(data, dict) and isinstance(data.get("items"), list):
        normalized["items"] = [item for item in ( _clean_object(piece) for piece in data.get("items", []) ) if item]
    return _normalize_for_intent(normalized)


def build_store_location_extraction(
    object_text: Optional[str],
    location_text: Optional[str],
    confidence: float,
) -> Optional[Dict[str, Any]]:
    items = split_location_objects(object_text)
    if not items:
        return None

    extraction = _build_extraction(
        intent="STORE_LOCATION",
        confidence=confidence,
        object_name=items[0],
        location_chain=[location_text] if location_text else [],
    )
    extraction["items"] = items
    return extraction


def build_store_reminder_extraction(
    objects_text: Optional[str],
    confidence: float,
    trigger_value: Optional[str] = None,
    context_note: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    items = split_reminder_items(objects_text)
    if not items:
        return None

    extraction = _build_extraction(
        intent="STORE_REMINDER",
        confidence=confidence,
        object_name=items[0],
        context_note=context_note,
        trigger_type="event" if trigger_value else None,
        trigger_value=normalize_event_trigger(trigger_value) if trigger_value else None,
    )
    extraction["items"] = items
    return extraction


def build_store_reminder_time_extraction(
    objects_text: Optional[str],
    confidence: float,
    trigger_value: Optional[str],
    context_note: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    items = split_reminder_items(objects_text)
    if not items:
        return None

    extraction = _build_extraction(
        intent="STORE_REMINDER",
        confidence=confidence,
        object_name=items[0],
        context_note=context_note,
        trigger_type="time",
        trigger_value=infer_ambiguous_time_trigger(trigger_value),
    )
    extraction["items"] = items
    return extraction


def build_query_reminder_extraction(
    confidence: float,
    trigger_value: Optional[str] = None,
    object_name: Optional[str] = None,
) -> Dict[str, Any]:
    return _build_extraction(
        intent="QUERY_REMINDER",
        confidence=confidence,
        object_name=object_name,
        trigger_type="event" if trigger_value else None,
        trigger_value=normalize_event_trigger(trigger_value) if trigger_value else None,
    )


def extract_with_mode(user_message: str, forced_intent: str) -> Optional[Dict[str, Any]]:
    text = user_message.strip()

    if forced_intent == "QUERY_LOCATION":
        query_location_patterns = [
            r"^where\s+(?:is|are)\s+(?P<object>.+?)\??$",
            r"^where\s+did\s+i\s+keep\s+(?P<object>.+?)\??$",
            r"^find\s+(?P<object>.+?)\??$",
            r"^which\s+shelf\s+has\s+(?P<object>.+?)\??$",
            r"^do\s+you\s+know\s+where\s+(?P<object>.+?)\s+is\??$",
        ]
        for pattern in query_location_patterns:
            match = re.match(pattern, text, flags=re.IGNORECASE)
            if match:
                return _build_extraction(
                    intent="QUERY_LOCATION",
                    confidence=0.99,
                    object_name=match.group("object"),
                )

        object_name = _clean_object(text)
        if object_name:
            return _build_extraction(
                intent="QUERY_LOCATION",
                confidence=0.94,
                object_name=object_name,
            )
        return None

    if forced_intent == "QUERY_REMINDER":
        item_time_query_match = re.match(
            r"^(?:when|what\s+time)\s+(?:(?:do|should)\s+)?i\s+(?:have\s+to\s+|need\s+to\s+|should\s+)?(?:take|get|buy)\s+(?:to\s+)?(?:my\s+|the\s+)?(?P<object>.+?)\??$",
            text,
            flags=re.IGNORECASE,
        )
        if item_time_query_match:
            return build_query_reminder_extraction(
                confidence=0.99,
                object_name=item_time_query_match.group("object"),
            )

        carry_query_match = re.match(
            r"^(?:(?:i am|i'm|im)\s+)?(?P<trigger>.+?)\s+(?:what\s+are\s+the\s+things\s+i\s+should\s+(?:carry|take|bring)|what\s+should\s+i\s+(?:carry|take|bring))\??$",
            text,
            flags=re.IGNORECASE,
        )
        if carry_query_match:
            return build_query_reminder_extraction(
                confidence=0.99,
                trigger_value=carry_query_match.group("trigger"),
            )

        manual_event_match = re.match(
            r"^(?:(?:i am|i'm|im)\s+)?(?P<trigger>(?:leav(?:e|ing)|liv(?:e|ing)|go(?:ing)?|com(?:e|ing))\s+(?:for|to)\s+(?:home|office|gym|class|work))\.?$",
            text,
            flags=re.IGNORECASE,
        )
        if manual_event_match:
            return build_query_reminder_extraction(
                confidence=0.98,
                trigger_value=manual_event_match.group("trigger"),
            )

        return build_query_reminder_extraction(confidence=0.99)

    if forced_intent == "STORE_REMINDER":
        event_take_match = re.match(
            r"^(?:before|when|whenever|while)\s+(?P<trigger>.+?)\s+remind\s+(?:me\s+)?to\s+(?:take|bring|carry)\s+(?P<objects>.+?)[.!?]?$",
            text,
            flags=re.IGNORECASE,
        )
        if event_take_match:
            return build_store_reminder_extraction(
                event_take_match.group("objects"),
                confidence=0.97,
                trigger_value=event_take_match.group("trigger"),
                context_note="carry before event",
            )

        reverse_event_take_match = re.match(
            r"^remind\s+(?:me\s+)?to\s+(?:take|bring|carry)\s+(?P<objects>.+?)\s+(?:by\s+)?(?:before|when|whenever|while)\s+(?P<trigger>.+?)[.!?]?$",
            text,
            flags=re.IGNORECASE,
        )
        if reverse_event_take_match:
            return build_store_reminder_extraction(
                reverse_event_take_match.group("objects"),
                confidence=0.97,
                trigger_value=reverse_event_take_match.group("trigger"),
                context_note="carry before event",
            )

        assigned_reminder_match = re.match(
            r"^remind\s+(?!me\b)(?P<assignee>[\w' -]+?)\s+to\s+(?P<action>buy|get|pick up|take|bring|carry)\s+(?P<object>.+?)(?:\s+(?:when|before)\s+(?P<trigger>.+?))?[.!?]?$",
            text,
            flags=re.IGNORECASE,
        )
        if assigned_reminder_match:
            object_text = assigned_reminder_match.group("object")
            if assigned_reminder_match.group("action").lower() == "buy":
                object_text = f"buy {object_text}"
            return build_store_reminder_extraction(
                object_text,
                confidence=0.95,
                trigger_value=assigned_reminder_match.group("trigger"),
                context_note="assigned family reminder",
            )

        after_event_reminder_match = re.match(
            r"^remind\s+(?:me\s+)?to\s+(?P<objects>.+?)\s+after\s+(?P<trigger>.+?)[.!?]?$",
            text,
            flags=re.IGNORECASE,
        )
        if after_event_reminder_match:
            return build_store_reminder_extraction(
                after_event_reminder_match.group("objects"),
                confidence=0.96,
                trigger_value=after_event_reminder_match.group("trigger"),
                context_note="after event",
            )

        time_reminder_match = re.match(
            r"^remind\s+(?:me\s+)?to\s+(?P<action>take|bring|carry|get|buy|pick up|pick-up)\s+(?P<objects>.+?)\s+at\s+(?P<trigger>\d{1,2}(?::\d{2})?\s*(?:am|pm)?)\.?$",
            text,
            flags=re.IGNORECASE,
        )
        if time_reminder_match:
            objects_text = time_reminder_match.group("objects")
            if time_reminder_match.group("action").lower() == "buy":
                objects_text = f"buy {objects_text}"
            return build_store_reminder_time_extraction(
                objects_text,
                confidence=0.96,
                trigger_value=time_reminder_match.group("trigger"),
            )

        reminder_low_stock = re.match(
            r"^(?P<object>.+?)\s+is\s+(?:almost over|running low|finishing|getting over)\b",
            text,
            flags=re.IGNORECASE,
        )
        if reminder_low_stock:
            return build_store_reminder_extraction(
                reminder_low_stock.group("object"),
                confidence=0.96,
                trigger_value="next grocery trip",
                context_note="running low",
            )

        reminder_patterns = [
            r"^remind\s+(?:me\s+)?to\s+(?:buy|get|pick up)\s+(?P<object>.+?)(?:\s+(?:when|tomorrow|later|next)\b.*)?[.!?]?$",
            r"^need\s+to\s+(?:buy|get|pick up)\s+(?P<object>.+?)(?:\s+when\b.*)?[.!?]?$",
            r"^need\s+to\s+get\s+(?P<object>.+?)\s+when\s+.+$",
            r"^add\s+(?P<object>.+?)\s+to\s+my\s+(?:grocery\s+)?list[.!?]?$",
        ]
        for pattern in reminder_patterns:
            match = re.match(pattern, text, flags=re.IGNORECASE)
            if match:
                return build_store_reminder_extraction(
                    match.group("object"),
                    confidence=0.95,
                )

        generic = build_store_reminder_extraction(text, confidence=0.9)
        if generic:
            return generic
        return None

    if forced_intent == "UPDATE":
        update_patterns = [
            r"^i\s+moved\s+(?P<object>.+?)\s+to\s+(?P<location>.+?)[.!?]?$",
            r"^(?:the\s+)?(?P<object>.+?)\s+is\s+now\s+in\s+(?P<location>.+?)(?:,.*)?[.!?]?$",
            r"^(?P<object>.+?)\s+(?:to|into|in|on|inside|under|at)\s+(?P<location>.+?)[.!?]?$",
        ]
        for pattern in update_patterns:
            match = re.match(pattern, text, flags=re.IGNORECASE)
            if match:
                return _build_extraction(
                    intent="UPDATE",
                    confidence=0.96,
                    object_name=match.group("object"),
                    location_chain=[match.group("location")],
                )
        return None

    if forced_intent == "STORE_LOCATION":
        store_location_patterns = [
            r"^i\s+(?:have\s+|['’]ve\s+)?kept\s+(?P<object>.+?)\s+(?:in|on|inside|under|at)\s+(?P<location>.+?)[.!?]?$",
            r"^i\s+kept\s+(?P<object>.+?)\s+(?:in|on|inside|under|at)\s+(?P<location>.+?)[.!?]?$",
            r"^i\s+put\s+(?P<object>.+?)\s+(?:in|on|inside|under|at)\s+(?P<location>.+?)[.!?]?$",
            r"^put\s+(?P<object>.+?)\s+(?:in|on|inside|under|at)\s+(?P<location>.+?)[.!?]?$",
            r"^(?P<object>.+?)\s+are\s+hanging\s+on\s+(?P<location>.+?)[.!?]?$",
            r"^(?P<object>.+?)\s+is\s+(?:in|on|inside|under|at)\s+(?P<location>.+?)[.!?]?$",
            r"^(?P<object>.+?)\s+(?:in|on|inside|under|at)\s+(?P<location>.+?)[.!?]?$",
        ]
        for pattern in store_location_patterns:
            match = re.match(pattern, text, flags=re.IGNORECASE)
            if match:
                return build_store_location_extraction(
                    match.group("object"),
                    match.group("location"),
                    confidence=0.95,
                )
        return None

    if forced_intent == "DELETE":
        delete_patterns = [
            r"^(?:remove|delete|forget)\s+(?P<object>.+?)(?:\s+from\b.*)?[.!?]?$",
            r"^i\s+threw\s+away\s+(?P<object>.+?)[.!?]?$",
        ]
        for pattern in delete_patterns:
            match = re.match(pattern, text, flags=re.IGNORECASE)
            if match:
                return _build_extraction(
                    intent="DELETE",
                    confidence=0.97,
                    object_name=match.group("object"),
                )

        object_name = _clean_object(text)
        if object_name:
            return _build_extraction(
                intent="DELETE",
                confidence=0.92,
                object_name=object_name,
            )
        return None

    return None


def coerce_to_intent(data: Dict[str, Any], forced_intent: str, user_message: str) -> Dict[str, Any]:
    fallback = extract_with_mode(user_message, forced_intent)
    if fallback is not None:
        return fallback

    coerced = dict(data)
    coerced["intent"] = forced_intent
    coerced["confidence"] = max(_coerce_confidence(coerced.get("confidence"), default=0.0), 0.9)

    if forced_intent in {"QUERY_LOCATION", "STORE_REMINDER", "DELETE"} and not coerced.get("object"):
        coerced["object"] = _clean_object(user_message)

    return normalize_extraction(coerced)


def extract_with_rules(user_message: str) -> Optional[Dict[str, Any]]:
    text = user_message.strip()
    lowered = text.lower()

    query_location_patterns = [
        r"^where\s+(?:is|are)\s+(?P<object>.+?)\??$",
        r"^where\s+did\s+i\s+keep\s+(?P<object>.+?)\??$",
        r"^find\s+(?P<object>.+?)\??$",
        r"^which\s+shelf\s+has\s+(?P<object>.+?)\??$",
        r"^do\s+you\s+know\s+where\s+(?P<object>.+?)\s+is\??$",
    ]
    for pattern in query_location_patterns:
        match = re.match(pattern, text, flags=re.IGNORECASE)
        if match:
            return _build_extraction(
                intent="QUERY_LOCATION",
                confidence=0.99,
                object_name=match.group("object"),
            )

    query_objects_in_location_patterns = [
        r"^what\s+(?:are|all)\s+(?:the\s+)?things\s+(?:kept|stored|placed)\s+(?:in|inside|at|on)\s+(?P<location>.+?)\??$",
        r"^what\s+(?:is|all\s+is)\s+(?:kept|stored|placed)\s+(?:in|inside|at|on)\s+(?P<location>.+?)\??$",
        r"^which\s+(?:things|items|objects)\s+(?:are\s+)?(?:kept|stored|placed)\s+(?:in|inside|at|on)\s+(?P<location>.+?)\??$",
        r"^what\s+(?:are|all\s+are)\s+(?:the\s+)?(?:things|items|objects|documents)\s+(?:in|inside|at|on)\s+(?P<location>.+?)\??$",
        r"^what(?:'s| is)\s+(?:in|inside)\s+(?P<location>.+?)\??$",
        r"^(?:show|list)\s+(?:me\s+)?(?:the\s+)?(?:things|items|objects|documents)\s+(?:in|inside|at|on)\s+(?P<location>.+?)\??$",
        r"^which\s+(?:things|items|objects|documents)\s+(?:do\s+i\s+have\s+)?(?:in|inside|at|on)\s+(?P<location>.+?)\??$",
    ]
    for pattern in query_objects_in_location_patterns:
        match = re.match(pattern, text, flags=re.IGNORECASE)
        if match:
            return _build_extraction(
                intent="QUERY_OBJECTS_IN_LOCATION",
                confidence=0.97,
                location_chain=[match.group("location")],
            )

    query_reminder_patterns = [
        r"^(?:what|which)\s+do\s+i\s+need\s+to\s+(?:buy|get)\??$",
        r"^(?:show|list)\s+(?:me\s+)?(?:my\s+)?reminders\??$",
        r"^what(?:'s| is)\s+on\s+my\s+(?:grocery\s+)?list\??$",
    ]
    for pattern in query_reminder_patterns:
        if re.match(pattern, text, flags=re.IGNORECASE):
            return build_query_reminder_extraction(confidence=0.99)

    item_time_query_match = re.match(
        r"^(?:when|what\s+time)\s+(?:(?:do|should)\s+)?i\s+(?:have\s+to\s+|need\s+to\s+|should\s+)?(?:take|get|buy)\s+(?:to\s+)?(?:my\s+|the\s+)?(?P<object>.+?)\??$",
        text,
        flags=re.IGNORECASE,
    )
    if item_time_query_match:
        return build_query_reminder_extraction(
            confidence=0.99,
            object_name=item_time_query_match.group("object"),
        )

    carry_query_match = re.match(
        r"^(?:(?:i am|i'm|im)\s+)?(?P<trigger>.+?)\s+(?:what\s+are\s+the\s+things\s+i\s+should\s+(?:carry|take|bring)|what\s+should\s+i\s+(?:carry|take|bring))\??$",
        text,
        flags=re.IGNORECASE,
    )
    if carry_query_match:
        return build_query_reminder_extraction(
            confidence=0.99,
            trigger_value=carry_query_match.group("trigger"),
        )

    manual_event_match = re.match(
        r"^(?:(?:i am|i'm|im)\s+)?(?P<trigger>(?:leav(?:e|ing)|liv(?:e|ing)|go(?:ing)?|com(?:e|ing))\s+(?:for|to)\s+(?:home|office|gym|class|work))\.?$",
        text,
        flags=re.IGNORECASE,
    )
    if manual_event_match:
        return build_query_reminder_extraction(
            confidence=0.98,
            trigger_value=manual_event_match.group("trigger"),
        )

    event_take_match = re.match(
        r"^(?:before|when|whenever|while)\s+(?P<trigger>.+?)\s+remind\s+(?:me\s+)?to\s+(?:take|bring|carry)\s+(?P<objects>.+?)[.!?]?$",
        text,
        flags=re.IGNORECASE,
    )
    if event_take_match:
        return build_store_reminder_extraction(
            event_take_match.group("objects"),
            confidence=0.97,
            trigger_value=event_take_match.group("trigger"),
            context_note="carry before event",
        )

    reverse_event_take_match = re.match(
        r"^remind\s+(?:me\s+)?to\s+(?:take|bring|carry)\s+(?P<objects>.+?)\s+(?:by\s+)?(?:before|when|whenever|while)\s+(?P<trigger>.+?)[.!?]?$",
        text,
        flags=re.IGNORECASE,
    )
    if reverse_event_take_match:
        return build_store_reminder_extraction(
            reverse_event_take_match.group("objects"),
            confidence=0.97,
            trigger_value=reverse_event_take_match.group("trigger"),
            context_note="carry before event",
        )

    assigned_reminder_match = re.match(
        r"^remind\s+(?!me\b)(?P<assignee>[\w' -]+?)\s+to\s+(?P<action>buy|get|pick up|take|bring|carry)\s+(?P<object>.+?)(?:\s+(?:when|before)\s+(?P<trigger>.+?))?[.!?]?$",
        text,
        flags=re.IGNORECASE,
    )
    if assigned_reminder_match:
        object_text = assigned_reminder_match.group("object")
        if assigned_reminder_match.group("action").lower() == "buy":
            object_text = f"buy {object_text}"
        return build_store_reminder_extraction(
            object_text,
            confidence=0.95,
            trigger_value=assigned_reminder_match.group("trigger"),
            context_note="assigned family reminder",
        )

    after_event_reminder_match = re.match(
        r"^remind\s+(?:me\s+)?to\s+(?P<objects>.+?)\s+after\s+(?P<trigger>.+?)[.!?]?$",
        text,
        flags=re.IGNORECASE,
    )
    if after_event_reminder_match:
        return build_store_reminder_extraction(
            after_event_reminder_match.group("objects"),
            confidence=0.96,
            trigger_value=after_event_reminder_match.group("trigger"),
            context_note="after event",
        )

    time_reminder_match = re.match(
        r"^remind\s+(?:me\s+)?to\s+(?P<action>take|bring|carry|get|buy|pick up|pick-up)\s+(?P<objects>.+?)\s+at\s+(?P<trigger>\d{1,2}(?::\d{2})?\s*(?:am|pm)?)\.?$",
        text,
        flags=re.IGNORECASE,
    )
    if time_reminder_match:
        objects_text = time_reminder_match.group("objects")
        if time_reminder_match.group("action").lower() == "buy":
            objects_text = f"buy {objects_text}"
        return build_store_reminder_time_extraction(
            objects_text,
            confidence=0.96,
            trigger_value=time_reminder_match.group("trigger"),
        )

    reminder_low_stock = re.match(
        r"^(?P<object>.+?)\s+is\s+(?:almost over|running low|finishing|getting over)\b",
        text,
        flags=re.IGNORECASE,
    )
    if reminder_low_stock:
        return build_store_reminder_extraction(
            reminder_low_stock.group("object"),
            confidence=0.96,
            trigger_value="next grocery trip",
            context_note="running low",
        )

    reminder_patterns = [
        r"^remind\s+(?:me\s+)?to\s+(?:buy|get|pick up)\s+(?P<object>.+?)(?:\s+(?:when|tomorrow|later|next)\b.*)?[.!?]?$",
        r"^need\s+to\s+(?:buy|get|pick up)\s+(?P<object>.+?)(?:\s+when\b.*)?[.!?]?$",
        r"^need\s+to\s+get\s+(?P<object>.+?)\s+when\s+.+$",
        r"^add\s+(?P<object>.+?)\s+to\s+my\s+(?:grocery\s+)?list[.!?]?$",
    ]
    for pattern in reminder_patterns:
        match = re.match(pattern, text, flags=re.IGNORECASE)
        if match:
            return build_store_reminder_extraction(
                match.group("object"),
                confidence=0.95,
            )

    update_patterns = [
        r"^i\s+moved\s+(?P<object>.+?)\s+to\s+(?P<location>.+?)[.!?]?$",
        r"^(?:the\s+)?(?P<object>.+?)\s+is\s+now\s+in\s+(?P<location>.+?)(?:,.*)?[.!?]?$",
    ]
    for pattern in update_patterns:
        match = re.match(pattern, text, flags=re.IGNORECASE)
        if match:
            return _build_extraction(
                intent="UPDATE",
                confidence=0.96,
                object_name=match.group("object"),
                location_chain=[match.group("location")],
            )

    store_location_patterns = [
        r"^i\s+(?:have\s+|['’]ve\s+)?kept\s+(?P<object>.+?)\s+(?:in|on|inside|under|at)\s+(?P<location>.+?)[.!?]?$",
        r"^i\s+kept\s+(?P<object>.+?)\s+(?:in|on|inside|under|at)\s+(?P<location>.+?)[.!?]?$",
        r"^i\s+put\s+(?P<object>.+?)\s+(?:in|on|inside|under|at)\s+(?P<location>.+?)[.!?]?$",
        r"^put\s+(?P<object>.+?)\s+(?:in|on|inside|under|at)\s+(?P<location>.+?)[.!?]?$",
        r"^(?P<object>.+?)\s+are\s+hanging\s+on\s+(?P<location>.+?)[.!?]?$",
        r"^(?P<object>.+?)\s+is\s+(?:in|on|inside|under|at)\s+(?P<location>.+?)[.!?]?$",
    ]
    for pattern in store_location_patterns:
        match = re.match(pattern, text, flags=re.IGNORECASE)
        if match:
            return build_store_location_extraction(
                match.group("object"),
                match.group("location"),
                confidence=0.95,
            )

    delete_patterns = [
        r"^(?:remove|delete|forget)\s+(?P<object>.+?)(?:\s+from\b.*)?[.!?]?$",
        r"^i\s+threw\s+away\s+(?P<object>.+?)[.!?]?$",
    ]
    for pattern in delete_patterns:
        match = re.match(pattern, text, flags=re.IGNORECASE)
        if match:
            return _build_extraction(
                intent="DELETE",
                confidence=0.97,
                object_name=match.group("object"),
            )

    if "?" in lowered and lowered.startswith("where "):
        return _build_extraction(intent="QUERY_LOCATION", confidence=0.9)

    return None


def extract_intent(user_message: str, forced_intent: Optional[str] = None) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """
    Extract intent and structured data from user message using Ollama.
    Returns (parsed_json, error_message)
    """
    if forced_intent is not None and forced_intent not in VALID_INTENTS:
        return None, f"Unsupported intent override: {forced_intent}"

    if forced_intent is not None:
        mode_based = extract_with_mode(user_message, forced_intent)
        if mode_based is not None:
            return mode_based, None

    rule_based = extract_with_rules(user_message)
    if rule_based is not None:
        if forced_intent is not None:
            return coerce_to_intent(rule_based, forced_intent, user_message), None
        return rule_based, None

    try:
        response = httpx.post(
            f"{OLLAMA_BASE_URL}/api/chat",
            json={
                "model": OLLAMA_MODEL,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user_message}
                ],
                "format": "json",
                "stream": False
            },
            timeout=30.0
        )
        response.raise_for_status()
        result = response.json()
        output = result.get("message", {}).get("content", "")

        parsed = normalize_extraction(json.loads(output))
        if forced_intent is not None:
            parsed = coerce_to_intent(parsed, forced_intent, user_message)

        if not validate_schema(parsed):
            return None, "Invalid schema in response"

        return parsed, None

    except json.JSONDecodeError as e:
        return retry_with_stricter_prompt(user_message)
    except httpx.RequestError as e:
        return None, f"Ollama request failed: {str(e)}"
    except Exception as e:
        return None, f"NLU extraction failed: {str(e)}"


def retry_with_stricter_prompt(user_message: str) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Retry with a stricter prompt when JSON parsing fails."""
    try:
        retry_prompt = RETRY_PROMPT.format(user_message=user_message)
        response = httpx.post(
            f"{OLLAMA_BASE_URL}/api/chat",
            json={
                "model": OLLAMA_MODEL,
                "messages": [
                    {"role": "system", "content": "You are a JSON extraction assistant. Return ONLY valid JSON."},
                    {"role": "user", "content": retry_prompt}
                ],
                "format": "json",
                "stream": False
            },
            timeout=30.0
        )
        response.raise_for_status()
        result = response.json()
        output = result.get("message", {}).get("content", "")

        parsed = normalize_extraction(json.loads(output))
        if forced_intent is not None:
            parsed = coerce_to_intent(parsed, forced_intent, user_message)

        if not validate_schema(parsed):
            return None, "Invalid schema after retry"

        return parsed, None

    except Exception as e:
        return None, f"Retry failed: {str(e)}"


def validate_schema(data: Dict[str, Any]) -> bool:
    """Validate the extracted JSON against expected schema."""
    if not isinstance(data, dict):
        return False

    if "intent" not in data or data["intent"] not in VALID_INTENTS:
        return False

    if "object" in data and data["object"] is not None and not isinstance(data["object"], str):
        return False

    if "location_chain" not in data or not isinstance(data["location_chain"], list):
        return False

    if "confidence" not in data or not isinstance(data["confidence"], (int, float)):
        return False

    if not (0.0 <= data["confidence"] <= 1.0):
        return False

    if "trigger" in data and data["trigger"] is not None:
        trigger = data["trigger"]
        if not isinstance(trigger, dict):
            return False
        if "type" in trigger and trigger["type"] not in {"time", "event", "manual", None}:
            return False

    return True
