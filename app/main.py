from contextlib import asynccontextmanager
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
from pathlib import Path
import re
import time
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, Request, Response
from fastapi import HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel
from app import database as db
from app.config import (
    AUTH_COOKIE_NAME,
    AUTH_SECRET,
    AUTH_SESSION_SECONDS,
    MIN_CONFIDENCE,
)
from agent.nlu import extract_intent
from app.handlers import (
    handle_store_location, handle_query_location,
    handle_query_objects_in_location,
    handle_store_reminder, handle_query_reminder,
    handle_update, handle_delete, handle_unknown
)
from app.responder import generate_response

BASE_DIR = Path(__file__).resolve().parents[1]
INDEX_HTML = (BASE_DIR / "static" / "index.html").read_text(encoding="utf-8")
LOGIN_HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Login - memoryOS AI</title>
  <style>
    :root {
      --paper: #f6f1e8;
      --ink: #1e2430;
      --muted: #6c7280;
      --accent: #0f766e;
      --line: rgba(30, 36, 48, 0.12);
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      min-height: 100vh;
      display: grid;
      place-items: center;
      font-family: "Avenir Next", "Segoe UI", sans-serif;
      color: var(--ink);
      background:
        radial-gradient(circle at top left, rgba(194, 124, 44, 0.16), transparent 26%),
        radial-gradient(circle at top right, rgba(15, 118, 110, 0.18), transparent 28%),
        linear-gradient(180deg, #efe8db 0%, #f8f3ea 100%);
      padding: 24px;
    }
    .login-card {
      width: min(420px, 100%);
      padding: 28px;
      border: 1px solid rgba(255, 255, 255, 0.52);
      border-radius: 24px;
      background: rgba(255, 250, 241, 0.9);
      box-shadow: 0 24px 60px rgba(30, 36, 48, 0.12);
    }
    h1 {
      margin: 0 0 8px;
      font-family: "Iowan Old Style", "Palatino Linotype", serif;
      font-size: 2.25rem;
      line-height: 1;
    }
    p {
      margin: 0 0 22px;
      color: var(--muted);
      line-height: 1.5;
    }
    label {
      display: block;
      margin: 14px 0 7px;
      font-size: 13px;
      font-weight: 700;
      color: var(--muted);
      text-transform: uppercase;
      letter-spacing: 0.08em;
    }
    input {
      width: 100%;
      border: 1px solid var(--line);
      border-radius: 14px;
      padding: 13px 14px;
      font: inherit;
      color: inherit;
      background: rgba(255, 255, 255, 0.9);
    }
    input:focus {
      outline: 2px solid rgba(15, 118, 110, 0.2);
      border-color: rgba(15, 118, 110, 0.42);
    }
    button {
      width: 100%;
      margin-top: 20px;
      border: 0;
      border-radius: 999px;
      padding: 13px 18px;
      background: var(--ink);
      color: white;
      font: inherit;
      font-weight: 700;
      cursor: pointer;
    }
    .status {
      min-height: 20px;
      margin-top: 14px;
      color: #b42318;
      font-size: 14px;
    }
  </style>
</head>
<body>
  <form class="login-card" id="loginForm">
    <h1>memoryOS AI</h1>
    <p>Sign in to your family memory desk, create a workspace, or join with an invite code.</p>
    <div style="display:flex; gap:8px; margin-bottom:14px;">
      <button type="button" id="signInTab" style="margin-top:0;">Sign in</button>
      <button type="button" id="registerTab" style="margin-top:0; background:#0f766e;">Register</button>
      <button type="button" id="joinTab" style="margin-top:0; background:#c27c2c;">Join</button>
    </div>
    <label for="username">Username</label>
    <input id="username" name="username" autocomplete="username" required autofocus>
    <label for="displayName" class="register-only" style="display:none;">Display name</label>
    <input id="displayName" class="register-only" style="display:none;" name="displayName" autocomplete="name">
    <label for="familyName" class="register-only" style="display:none;">Family name</label>
    <input id="familyName" class="register-only" style="display:none;" name="familyName" placeholder="Example: Sharma Family">
    <label for="inviteCode" class="join-only" style="display:none;">Invite code</label>
    <input id="inviteCode" class="join-only" style="display:none;" name="inviteCode" placeholder="Example: A1B2C3D4">
    <label for="password">Password</label>
    <input id="password" name="password" type="password" autocomplete="current-password" required>
    <button type="submit" id="submitButton">Sign in</button>
    <div class="status" id="statusText"></div>
  </form>
  <script>
    const form = document.getElementById("loginForm");
    const statusText = document.getElementById("statusText");
    const signInTab = document.getElementById("signInTab");
    const registerTab = document.getElementById("registerTab");
    const joinTab = document.getElementById("joinTab");
    const submitButton = document.getElementById("submitButton");
    let authMode = "login";

    function setAuthMode(mode) {
      authMode = mode;
      const isRegister = authMode === "register";
      const isJoin = authMode === "join";
      document.querySelectorAll(".register-only").forEach((el) => {
        el.style.display = isRegister ? "block" : "none";
      });
      document.querySelectorAll(".join-only").forEach((el) => {
        el.style.display = isJoin ? "block" : "none";
      });
      submitButton.textContent = isRegister ? "Create family workspace" : (isJoin ? "Join family" : "Sign in");
      statusText.textContent = "";
    }

    signInTab.addEventListener("click", () => setAuthMode("login"));
    registerTab.addEventListener("click", () => setAuthMode("register"));
    joinTab.addEventListener("click", () => setAuthMode("join"));

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      statusText.textContent = "Signing in...";

      const username = document.getElementById("username").value.trim();
      const password = document.getElementById("password").value;
      const displayName = document.getElementById("displayName").value.trim();
      const familyName = document.getElementById("familyName").value.trim();
      const inviteCode = document.getElementById("inviteCode").value.trim();

      try {
        const isRegistration = authMode === "register" || authMode === "join";
        const response = await fetch(isRegistration ? "/api/register" : "/api/login", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ username, password, display_name: displayName, family_name: familyName, invite_code: inviteCode })
        });

        if (!response.ok) {
          const payload = await response.json().catch(() => ({ detail: "Login failed" }));
          throw new Error(payload.detail || "Login failed");
        }

        window.location.href = "/";
      } catch (error) {
        statusText.textContent = error.message;
      }
    });
  </script>
</body>
</html>
"""

FAMILY_MANAGEMENT_HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Family Management - memoryOS AI</title>
  <style>
    :root {
      --paper: #f6f1e8;
      --ink: #1e2430;
      --muted: #6c7280;
      --accent: #0f766e;
      --line: rgba(30, 36, 48, 0.12);
      --error: #b42318;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      min-height: 100vh;
      font-family: "Avenir Next", "Segoe UI", sans-serif;
      color: var(--ink);
      background:
        radial-gradient(circle at top left, rgba(194, 124, 44, 0.16), transparent 26%),
        radial-gradient(circle at top right, rgba(15, 118, 110, 0.18), transparent 28%),
        linear-gradient(180deg, #efe8db 0%, #f8f3ea 100%);
      padding: 24px;
    }
    .container {
      max-width: 800px;
      margin: 0 auto;
    }
    header {
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-bottom: 32px;
    }
    h1 {
      margin: 0;
      font-family: "Iowan Old Style", "Palatino Linotype", serif;
      font-size: 2rem;
    }
    .header-actions {
      display: flex;
      gap: 12px;
    }
    button {
      border: 0;
      border-radius: 999px;
      padding: 10px 16px;
      background: var(--ink);
      color: white;
      font: inherit;
      font-weight: 700;
      cursor: pointer;
      font-size: 14px;
    }
    button:hover { opacity: 0.9; }
    button.secondary {
      background: var(--accent);
    }
    .card {
      background: rgba(255, 250, 241, 0.9);
      border: 1px solid rgba(255, 255, 255, 0.52);
      border-radius: 16px;
      padding: 24px;
      margin-bottom: 20px;
      box-shadow: 0 8px 24px rgba(30, 36, 48, 0.08);
    }
    .card h2 {
      margin: 0 0 16px;
      font-size: 1.25rem;
      color: var(--ink);
    }
    .form-group {
      margin-bottom: 16px;
    }
    label {
      display: block;
      margin-bottom: 6px;
      font-size: 13px;
      font-weight: 700;
      color: var(--muted);
      text-transform: uppercase;
      letter-spacing: 0.08em;
    }
    input, select {
      width: 100%;
      border: 1px solid var(--line);
      border-radius: 10px;
      padding: 10px 12px;
      font: inherit;
      color: inherit;
      background: rgba(255, 255, 255, 0.9);
    }
    input:focus, select:focus {
      outline: 2px solid rgba(15, 118, 110, 0.2);
      border-color: rgba(15, 118, 110, 0.42);
    }
    .status {
      padding: 12px;
      border-radius: 8px;
      margin-bottom: 16px;
      font-size: 14px;
    }
    .status.success {
      background: rgba(34, 197, 94, 0.1);
      color: #166534;
    }
    .status.error {
      background: rgba(220, 38, 38, 0.1);
      color: var(--error);
    }
    .members-list {
      display: grid;
      gap: 12px;
    }
    .member-item {
      display: flex;
      justify-content: space-between;
      align-items: center;
      padding: 14px;
      background: rgba(255, 255, 255, 0.5);
      border: 1px solid var(--line);
      border-radius: 10px;
    }
    .member-info {
      flex: 1;
    }
    .member-name {
      font-weight: 600;
      color: var(--ink);
    }
    .member-username {
      font-size: 13px;
      color: var(--muted);
    }
    .member-role {
      font-size: 12px;
      display: inline-block;
      padding: 4px 8px;
      border-radius: 4px;
      background: rgba(15, 118, 110, 0.1);
      color: var(--accent);
      margin-top: 4px;
    }
    .member-actions {
      display: flex;
      gap: 8px;
    }
    .btn-remove {
      background: var(--error);
      padding: 8px 12px;
      font-size: 12px;
    }
    .btn-remove:hover { opacity: 0.9; }
    .empty-state {
      text-align: center;
      padding: 32px;
      color: var(--muted);
    }
    .current-user-banner {
      background: rgba(15, 118, 110, 0.1);
      border-left: 4px solid var(--accent);
      padding: 16px;
      border-radius: 8px;
      margin-bottom: 24px;
    }
    .current-user-banner p { margin: 0; }
  </style>
</head>
<body>
  <div class="container">
    <header>
      <h1>👨‍👩‍👧 Family</h1>
      <div class="header-actions">
        <button onclick="location.href='/'" class="secondary">Back</button>
        <button onclick="location.href='/api/logout'; location.href='/login'" class="secondary">Logout</button>
      </div>
    </header>

    <div class="current-user-banner" id="currentUserBanner">
      <p id="currentUserText"></p>
    </div>

    <div class="card" id="addMemberCard" style="display:none;">
      <h2>Create Invite Code</h2>
      <div id="addStatus" class="status" style="display:none;"></div>
      <form id="addMemberForm" onsubmit="handleAddMember(event)">
        <div class="form-group">
          <label for="newRole">Invite role</label>
          <select id="newRole">
            <option value="member">Member (can view shared memories)</option>
            <option value="admin">Admin (can manage members)</option>
          </select>
        </div>
        <button type="submit">Create Invite</button>
      </form>
    </div>

    <div class="card">
      <h2>Family Members</h2>
      <div id="membersList" class="members-list">
        <p style="text-align:center; color:var(--muted);">Loading...</p>
      </div>
    </div>
  </div>

  <script>
    let currentUser = null;
    let isAdmin = false;

    async function loadMembers() {
      try {
        const resp = await fetch('/api/family/members');
        if (!resp.ok) {
          if (resp.status === 401) {
            location.href = '/login';
          }
          throw new Error('Failed to load members');
        }
        const data = await resp.json();
        currentUser = data.current_user;
        isAdmin = data.current_user === data.current_user; // Check later
        
        // Update current user banner
        const currentMember = data.members.find(m => m.username === data.current_user);
        const displayName = currentMember?.display_name || data.current_user;
        document.getElementById('currentUserText').textContent = `You are logged in as ${displayName} (${data.current_user})`;
        
        // Show add member form only for admins
        const adminInfo = data.members.find(m => m.username === data.current_user);
        if (adminInfo && adminInfo.role === 'admin') {
          document.getElementById('addMemberCard').style.display = 'block';
          isAdmin = true;
        }

        // Render members
        const list = document.getElementById('membersList');
        if (data.members.length === 0) {
          list.innerHTML = '<p class="empty-state">No family members yet.</p>';
        } else {
          list.innerHTML = data.members.map(member => `
            <div class="member-item">
              <div class="member-info">
                <div class="member-name">${escapeHtml(member.display_name)}</div>
                <div class="member-username">@${escapeHtml(member.username)}</div>
                <div class="member-role">${member.role.toUpperCase()}</div>
              </div>
              <div class="member-actions">
                ${isAdmin && member.username !== data.current_user 
                  ? `<button class="btn-remove" onclick="removeMember('${member.username}')">Remove</button>` 
                  : ''}
              </div>
            </div>
          `).join('');
        }
      } catch (error) {
        document.getElementById('membersList').innerHTML = `<p class="empty-state" style="color:var(--error);">${error.message}</p>`;
      }
    }

    async function handleAddMember(event) {
      event.preventDefault();
      const role = document.getElementById('newRole').value;
      const statusDiv = document.getElementById('addStatus');

      statusDiv.textContent = 'Creating invite...';
      statusDiv.className = 'status';
      statusDiv.style.display = 'block';

      try {
        const resp = await fetch('/api/family/invites', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ role }),
        });

        const data = await resp.json();
        if (!resp.ok) {
          throw new Error(data.detail || data.error || 'Failed to create invite');
        }

        statusDiv.textContent = `Invite code: ${data.code}`;
        statusDiv.className = 'status success';
        document.getElementById('addMemberForm').reset();
        setTimeout(() => loadMembers(), 500);
      } catch (error) {
        statusDiv.textContent = `✗ ${error.message}`;
        statusDiv.className = 'status error';
      }
    }

    async function removeMember(username) {
      if (!confirm(`Remove ${username} from family? This cannot be undone.`)) return;

      try {
        const resp = await fetch(`/api/family/members/${username}`, { method: 'DELETE' });
        if (!resp.ok) {
          const data = await resp.json();
          throw new Error(data.detail || 'Failed to remove member');
        }
        loadMembers();
      } catch (error) {
        alert(`Error: ${error.message}`);
      }
    }

    function escapeHtml(text) {
      const div = document.createElement('div');
      div.textContent = text;
      return div.innerHTML;
    }

    loadMembers();
  </script>
</body>
</html>
"""

MODE_TO_INTENT = {
    "store_location": "STORE_LOCATION",
    "query_location": "QUERY_LOCATION",
    "store_reminder": "STORE_REMINDER",
    "query_reminder": "QUERY_REMINDER",
    "update": "UPDATE",
    "delete": "DELETE",
}
VALID_CHAT_MODES = {"auto", *MODE_TO_INTENT.keys()}
PENDING_LOCATION_CONFIRMATIONS = "location_confirmation"
PENDING_REMINDER_DURATIONS = "reminder_duration"
PENDING_REMINDER_TASK_CONFIRMATIONS = "reminder_task_confirmation"
PENDING_TRIGGERED_REMINDERS_BY_USER = "triggered_reminders"


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    yield


app = FastAPI(title="memoryOS AI", lifespan=lifespan)


class ChatRequest(BaseModel):
    text: str
    mode: str = "auto"


class LoginRequest(BaseModel):
    username: str
    password: str


class RegisterRequest(BaseModel):
    username: str
    password: str
    display_name: Optional[str] = None
    family_name: Optional[str] = None
    invite_code: Optional[str] = None


class FamilyMemberCreateRequest(BaseModel):
    username: str
    password: str
    display_name: Optional[str] = None
    role: str = "member"


class FamilyInviteCreateRequest(BaseModel):
    role: str = "member"


class ChatResponse(BaseModel):
    reply: str
    intent: str = "UNKNOWN"
    mode: str = "auto"


class DeleteResponse(BaseModel):
    success: bool
    deleted_id: int
    deleted_type: str


def normalize_mode(mode: str) -> str:
    cleaned = (mode or "auto").strip().lower()
    return cleaned if cleaned in VALID_CHAT_MODES else "auto"


def missing_fields_for_intent(intent: str, extracted: Dict[str, object]) -> List[str]:
    missing: List[str] = []

    if intent in {"STORE_LOCATION", "UPDATE"}:
        if not extracted.get("object"):
            missing.append("item")
        if not extracted.get("location_chain"):
            missing.append("location")
    elif intent in {"QUERY_LOCATION", "STORE_REMINDER", "DELETE"}:
        if not extracted.get("object"):
            missing.append("item")

    return missing


def missing_fields_reply(intent: str) -> str:
    if intent == "STORE_LOCATION":
        return "Store Location mode needs both an item and a place, like: passport in grey drawer."
    if intent == "QUERY_LOCATION":
        return "Ask Location mode needs the item name, like: passport."
    if intent == "STORE_REMINDER":
        return "Add Reminder mode needs the item to remember, like: milk."
    if intent == "UPDATE":
        return "Update mode needs both an item and a new place, like: charger to living room."
    if intent == "DELETE":
        return "Delete mode needs the item to remove, like: passport."
    return "I need a little more detail to do that."


def _word_count(value: str) -> int:
    return len(re.findall(r"[A-Za-z0-9']+", value))


def _is_vague_phrase(value: object) -> bool:
    if not isinstance(value, str):
        return True

    cleaned = value.strip().lower()
    return cleaned in {
        "",
        "it",
        "this",
        "that",
        "thing",
        "things",
        "stuff",
        "something",
        "somewhere",
        "anything",
    }


def _looks_like_unparsed_command(value: object) -> bool:
    if not isinstance(value, str):
        return True

    cleaned = value.strip().lower()
    return bool(re.search(r"\b(remind|where|what|kept|moved|delete|forget)\b", cleaned))


def pre_extraction_safety_issue(raw_text: str) -> Optional[str]:
    cleaned = re.sub(r"\s+", " ", raw_text.strip().lower())
    if not cleaned:
        return "I need a little more detail to do that."

    if re.match(
        r"^where\s+.+\b(?:kept|stored|placed|put)\b.+\b(?:in|inside|on|at|under)\b",
        cleaned,
    ):
        return (
            "I can see an item and a place, but the sentence is ambiguous. "
            "Please ask like 'Where is my passport?' or save like 'I kept my passport in the drawer.'"
        )

    if re.search(r"\b(?:maybe|tomorrow|yesterday|office|gym)\b", cleaned):
        has_clear_action = re.search(
            r"\b(?:where|find|kept|put|is|are|remind|need|add|moved|delete|remove|forget)\b",
            cleaned,
        )
        has_location_preposition = re.search(r"\b(?:in|inside|on|at|under|to)\b", cleaned)
        if not has_clear_action and not has_location_preposition:
            return (
                "I could not tell whether this is a memory, reminder, or question. "
                "Could you rephrase it as a full sentence?"
            )

    return None


def semantic_safety_issue(intent: str, extracted: Dict[str, object]) -> Optional[str]:
    if intent == "QUERY_LOCATION":
        if _is_vague_phrase(extracted.get("object")):
            return "I need the item name before I can search for it."

    if intent == "DELETE":
        if _is_vague_phrase(extracted.get("object")):
            return "I need the item name before deleting a memory."

    if intent == "STORE_REMINDER":
        raw_items = extracted.get("items")
        items = raw_items if isinstance(raw_items, list) and raw_items else [extracted.get("object")]

        for item in items:
            if _is_vague_phrase(item):
                return "I need the reminder item before saving it."
            if _looks_like_unparsed_command(item) or _word_count(str(item)) > 8:
                return "I understood this as a reminder, but the item looks unclear. Could you rephrase it?"

        trigger = extracted.get("trigger") if isinstance(extracted.get("trigger"), dict) else {}
        if trigger.get("type") == "event" and _is_vague_phrase(trigger.get("value")):
            return "I need the event for this reminder before saving it."

    if intent in {"STORE_LOCATION", "UPDATE"}:
        raw_items = extracted.get("items")
        items = raw_items if isinstance(raw_items, list) and raw_items else [extracted.get("object")]
        location_chain = extracted.get("location_chain")
        locations = location_chain if isinstance(location_chain, list) else []

        for item in items:
            if _is_vague_phrase(item):
                return "I need the item name before saving this location."
            if _looks_like_unparsed_command(item) or _word_count(str(item)) > 8:
                return "I understood this as a location memory, but the item name looks unclear. Could you rephrase it?"
        if not locations or any(_is_vague_phrase(location) for location in locations):
            return "I need the location before saving this memory."

    return None


def _is_update_confirmation(text: str) -> bool:
    cleaned = text.strip().lower()
    return cleaned in {
        "yes",
        "update",
        "update it",
        "update this",
        "update memory",
        "update the memory",
        "replace",
        "replace it",
        "overwrite",
        "overwrite it",
    }


def _extract_new_document_name(text: str) -> Optional[str]:
    cleaned = text.strip()
    patterns = [
        r"^(?:save|store|keep)\s+(?:it|this)?\s*as\s+(?P<name>.+?)\.?$",
        r"^(?:call|name)\s+(?:it|this)\s+(?P<name>.+?)\.?$",
        r"^(?:this\s+is|it\s+is|it's)\s+(?P<name>.+?)\.?$",
    ]

    for pattern in patterns:
        match = re.match(pattern, cleaned, flags=re.IGNORECASE)
        if match:
            name = match.group("name").strip(" \t\r\n.,!?")
            return name or None

    return None


def _is_new_document_intent_without_name(text: str) -> bool:
    cleaned = text.strip().lower()
    return cleaned in {
        "no",
        "new",
        "new document",
        "different",
        "different document",
        "another document",
        "save new",
        "save as new",
    }


def _pending_key(username: Optional[str]) -> str:
    return username or "__anonymous__"


def _get_pending(action_type: str, username: Optional[str]) -> Optional[Dict[str, Any]]:
    return db.get_pending_action(_pending_key(username), action_type)


def _set_pending(action_type: str, username: Optional[str], value: Dict[str, Any]) -> None:
    db.upsert_pending_action(_pending_key(username), action_type, value)


def _clear_pending(action_type: str, username: Optional[str]) -> None:
    db.clear_pending_action(_pending_key(username), action_type)


def clear_all_pending_for_user(username: Optional[str]) -> None:
    db.clear_pending_actions(_pending_key(username))


def clear_all_pending_state() -> None:
    db.clear_pending_actions()


def _extract_update_choice(text: str, max_choice: int) -> Optional[int]:
    cleaned = text.strip().lower()
    match = re.match(r"^(?:update|use|choose|select)\s+(?P<number>\d+)$", cleaned)
    if not match:
        return None

    choice = int(match.group("number"))
    if 1 <= choice <= max_choice:
        return choice

    return None


def handle_pending_location_confirmation(raw_text: str, username: Optional[str] = None) -> Optional[ChatResponse]:
    pending = _get_pending(PENDING_LOCATION_CONFIRMATIONS, username)
    if pending is None:
        return None

    if _is_update_confirmation(raw_text):
        similar_memories = pending.get("similar_memories") or []
        if similar_memories:
            if len(similar_memories) > 1:
                return ChatResponse(
                    reply=f"Which one should I update? Reply like: update 1.",
                    intent="STORE_LOCATION",
                    mode=pending["mode"],
                )

            selected_memory = similar_memories[0]
            new_extracted = dict(pending["extracted"])
            new_extracted["object"] = selected_memory["object_name"]
            new_extracted["items"] = [selected_memory["object_name"]]
            _clear_pending(PENDING_LOCATION_CONFIRMATIONS, username)
            result = handle_store_location(
                new_extracted,
                pending["raw_text"],
                confirm_duplicate_update=True,
                username=pending.get("username"),
                family_id=pending.get("family_id"),
            )
            return ChatResponse(
                reply=generate_response(result, "STORE_LOCATION"),
                intent="STORE_LOCATION",
                mode=pending["mode"],
            )

        _clear_pending(PENDING_LOCATION_CONFIRMATIONS, username)
        result = handle_store_location(
            pending["extracted"],
            pending["raw_text"],
            confirm_duplicate_update=True,
            username=pending.get("username"),
            family_id=pending.get("family_id"),
        )
        return ChatResponse(
            reply=generate_response(result, "STORE_LOCATION"),
            intent="STORE_LOCATION",
            mode=pending["mode"],
        )

    similar_memories = pending.get("similar_memories") or []
    update_choice = _extract_update_choice(raw_text, len(similar_memories))
    if update_choice is not None:
        selected_memory = similar_memories[update_choice - 1]
        new_extracted = dict(pending["extracted"])
        new_extracted["object"] = selected_memory["object_name"]
        new_extracted["items"] = [selected_memory["object_name"]]
        _clear_pending(PENDING_LOCATION_CONFIRMATIONS, username)
        result = handle_store_location(
            new_extracted,
            pending["raw_text"],
            confirm_duplicate_update=True,
            username=pending.get("username"),
            family_id=pending.get("family_id"),
        )
        return ChatResponse(
            reply=generate_response(result, "STORE_LOCATION"),
            intent="STORE_LOCATION",
            mode=pending["mode"],
        )

    new_name = _extract_new_document_name(raw_text)
    if new_name:
        new_extracted = dict(pending["extracted"])
        duplicate_object = pending.get("duplicate_object")
        if isinstance(new_extracted.get("items"), list) and duplicate_object:
            new_items = [
                new_name if item.lower() == duplicate_object.lower() else item
                for item in new_extracted["items"]
            ]
            new_extracted["items"] = new_items
            new_extracted["object"] = new_items[0] if new_items else new_name
        else:
            new_extracted["object"] = new_name
        result = handle_store_location(new_extracted, pending["raw_text"], username=pending.get("username"), family_id=pending.get("family_id"))

        if result.get("requires_duplicate_confirmation") or result.get("requires_similar_confirmation"):
            _set_pending(
                PENDING_LOCATION_CONFIRMATIONS,
                username,
                {
                    "extracted": new_extracted,
                    "raw_text": pending["raw_text"],
                    "mode": pending["mode"],
                    "duplicate_object": result.get("object"),
                    "similar_memories": result.get("similar_memories"),
                    "username": pending.get("username"),
                    "family_id": pending.get("family_id"),
                },
            )
        else:
            _clear_pending(PENDING_LOCATION_CONFIRMATIONS, username)

        return ChatResponse(
            reply=generate_response(result, "STORE_LOCATION"),
            intent="STORE_LOCATION",
            mode=pending["mode"],
        )

    if _is_new_document_intent_without_name(raw_text):
        if similar_memories:
            _clear_pending(PENDING_LOCATION_CONFIRMATIONS, username)
            result = handle_store_location(
                pending["extracted"],
                pending["raw_text"],
                skip_similar_confirmation=True,
                username=pending.get("username"),
                family_id=pending.get("family_id"),
            )
            return ChatResponse(
                reply=generate_response(result, "STORE_LOCATION"),
                intent="STORE_LOCATION",
                mode=pending["mode"],
            )

        return ChatResponse(
            reply="What should I call this document? Reply like: save as mom's passport.",
            intent="STORE_LOCATION",
            mode=pending["mode"],
        )

    return ChatResponse(
        reply="Please reply with 'update it', 'update 1', 'save as new', or 'save as <document name>'.",
        intent="STORE_LOCATION",
        mode=pending["mode"],
    )


def _format_utc_datetime(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


MONTH_NAME_TO_NUMBER = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}


def _end_of_day_utc(year: int, month: int, day: int) -> Optional[str]:
    try:
        expires_at = datetime(year, month, day, 23, 59, 59, tzinfo=timezone.utc)
    except ValueError:
        return None
    return _format_utc_datetime(expires_at)


def _infer_year(month: int, day: int, now: datetime) -> int:
    year = now.year
    try:
        candidate = datetime(year, month, day, tzinfo=timezone.utc).date()
    except ValueError:
        return year
    if candidate < now.astimezone(timezone.utc).date():
        return year + 1
    return year


def parse_reminder_until_date(cleaned: str, now: Optional[datetime] = None) -> Optional[str]:
    now = now or datetime.now(timezone.utc)
    now = now.astimezone(timezone.utc)
    date_text = re.sub(r"^(?:until|till|through|up to)\s+", "", cleaned).strip()
    date_text = re.sub(r"\b(\d{1,2})(?:st|nd|rd|th)\b", r"\1", date_text)

    if date_text == "today":
        return _end_of_day_utc(now.year, now.month, now.day)

    if date_text == "tomorrow":
        tomorrow = now + timedelta(days=1)
        return _end_of_day_utc(tomorrow.year, tomorrow.month, tomorrow.day)

    iso_match = re.match(r"^(?P<year>\d{4})[-/](?P<month>\d{1,2})[-/](?P<day>\d{1,2})$", date_text)
    if iso_match:
        return _end_of_day_utc(
            int(iso_match.group("year")),
            int(iso_match.group("month")),
            int(iso_match.group("day")),
        )

    numeric_match = re.match(r"^(?P<day>\d{1,2})[-/](?P<month>\d{1,2})(?:[-/](?P<year>\d{4}))?$", date_text)
    if numeric_match:
        day = int(numeric_match.group("day"))
        month = int(numeric_match.group("month"))
        year = int(numeric_match.group("year")) if numeric_match.group("year") else _infer_year(month, day, now)
        return _end_of_day_utc(year, month, day)

    day_month_match = re.match(
        r"^(?P<day>\d{1,2})\s+(?P<month>[a-z]+)(?:\s+(?P<year>\d{4}))?$",
        date_text,
    )
    if day_month_match:
        month = MONTH_NAME_TO_NUMBER.get(day_month_match.group("month"))
        if month is None:
            return None
        day = int(day_month_match.group("day"))
        year = int(day_month_match.group("year")) if day_month_match.group("year") else _infer_year(month, day, now)
        return _end_of_day_utc(year, month, day)

    month_day_match = re.match(
        r"^(?P<month>[a-z]+)\s+(?P<day>\d{1,2})(?:\s+(?P<year>\d{4}))?$",
        date_text,
    )
    if month_day_match:
        month = MONTH_NAME_TO_NUMBER.get(month_day_match.group("month"))
        if month is None:
            return None
        day = int(month_day_match.group("day"))
        year = int(month_day_match.group("year")) if month_day_match.group("year") else _infer_year(month, day, now)
        return _end_of_day_utc(year, month, day)

    return None


def parse_reminder_duration(raw_text: str, now: Optional[datetime] = None) -> Optional[Dict[str, Optional[str]]]:
    cleaned = raw_text.strip().lower()
    cleaned = re.sub(r"\s+", " ", cleaned)

    if cleaned in {
        "forever",
        "keep forever",
        "always",
        "keep always",
        "recurring",
        "repeat",
        "keep it forever",
    }:
        return {"scope": "recurring", "expires_at": None}

    if cleaned in {
        "once",
        "one time",
        "only once",
        "just once",
        "remove after reminding",
        "delete after reminding",
    }:
        return {"scope": "once", "expires_at": None}

    match = re.match(r"^(?:for|keep for)\s+(?P<count>\d+)\s+day(?:s)?$", cleaned)
    if match:
        days = int(match.group("count"))
        if days <= 0:
            return None
        expires_at = (now or datetime.now(timezone.utc)).astimezone(timezone.utc) + timedelta(days=days)
        return {"scope": "until_date", "expires_at": _format_utc_datetime(expires_at)}

    if re.match(r"^(?:until|till|through|up to)\s+", cleaned):
        expires_at = parse_reminder_until_date(cleaned, now=now)
        if expires_at:
            return {"scope": "until_date", "expires_at": expires_at}

    return None


def handle_pending_reminder_duration(raw_text: str, username: Optional[str] = None) -> Optional[ChatResponse]:
    pending = _get_pending(PENDING_REMINDER_DURATIONS, username)
    if pending is None:
        return None

    duration = parse_reminder_duration(raw_text)
    if duration is None:
        return ChatResponse(
            reply="Please reply with 'once', 'forever', 'for 7 days', or 'until 30 May'.",
            intent="STORE_REMINDER",
            mode=pending["mode"],
        )

    reminder_ids = pending.get("reminder_ids", [])
    scope = duration["scope"]
    expires_at = duration["expires_at"]
    db.update_reminder_lifecycle(reminder_ids, scope, expires_at, username=pending.get("username"), family_id=pending.get("family_id"))
    _clear_pending(PENDING_REMINDER_DURATIONS, username)

    if scope == "once":
        detail = "I will remove it after it is triggered once."
    elif scope == "recurring":
        detail = "I will keep it forever."
    else:
        detail = f"I will keep it until {expires_at} UTC."

    return ChatResponse(
        reply=f"Done. {detail}",
        intent="STORE_REMINDER",
        mode=pending["mode"],
    )


def handle_pending_reminder_task_confirmation(raw_text: str, username: Optional[str] = None) -> Optional[ChatResponse]:
    pending = _get_pending(PENDING_REMINDER_TASK_CONFIRMATIONS, username)
    if pending is None:
        return None

    cleaned = raw_text.strip().lower()
    if cleaned in {"keep both", "save both", "add this too", "keep"}:
        result = handle_store_reminder(
            pending["extracted"],
            pending["raw_text"],
            username=pending.get("username"),
            family_id=pending.get("family_id"),
            assigned_to_username=pending.get("assigned_to_username"),
            skip_task_confirmation=True,
        )
        _clear_pending(PENDING_REMINDER_TASK_CONFIRMATIONS, username)
        return ChatResponse(
            reply=generate_response(result, "STORE_REMINDER"),
            intent="STORE_REMINDER",
            mode=pending["mode"],
        )

    if cleaned in {"reassign task", "reassign", "move task", "replace task"}:
        item = (pending["extracted"].get("items") or [pending["extracted"].get("object")])[0]
        existing = db.find_similar_active_reminders(
            item,
            family_id=pending.get("family_id"),
            trigger_value=(pending["extracted"].get("trigger") or {}).get("value"),
        )
        if existing:
            db.delete_reminder_by_id(existing[0]["id"], family_id=pending.get("family_id"))
        result = handle_store_reminder(
            pending["extracted"],
            pending["raw_text"],
            username=pending.get("username"),
            family_id=pending.get("family_id"),
            assigned_to_username=pending.get("assigned_to_username"),
            skip_task_confirmation=True,
        )
        _clear_pending(PENDING_REMINDER_TASK_CONFIRMATIONS, username)
        return ChatResponse(
            reply=generate_response(result, "STORE_REMINDER"),
            intent="STORE_REMINDER",
            mode=pending["mode"],
        )

    return ChatResponse(
        reply="Please reply with 'keep both' or 'reassign task'.",
        intent="STORE_REMINDER",
        mode=pending["mode"],
    )


def handle_pending_triggered_reminders(raw_text: str, username: Optional[str] = None) -> Optional[ChatResponse]:
    pending = _get_pending(PENDING_TRIGGERED_REMINDERS_BY_USER, username)
    if pending is None:
        return None

    cleaned = raw_text.strip().lower()
    if cleaned in {"done", "completed", "complete", "mark done", "mark as done", "remove", "remove them"}:
        reminder_ids = pending.get("reminder_ids", [])
        db.mark_reminders_done(
            reminder_ids,
            username=pending.get("username"),
            family_id=pending.get("family_id"),
        )
        _clear_pending(PENDING_TRIGGERED_REMINDERS_BY_USER, username)
        return ChatResponse(
            reply="Done. I marked those reminders as completed.",
            intent="QUERY_REMINDER",
            mode=pending.get("mode", "auto"),
        )

    if cleaned in {"keep", "keep them", "keep reminder", "keep reminders", "not done", "not yet"}:
        _clear_pending(PENDING_TRIGGERED_REMINDERS_BY_USER, username)
        return ChatResponse(
            reply="Okay, I will keep those reminders active.",
            intent="QUERY_REMINDER",
            mode=pending.get("mode", "auto"),
        )

    return None


def _base64url_encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _base64url_decode(value: str) -> bytes:
    padded = value + "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(padded.encode("ascii"))


def create_session_token(username: str) -> str:
    payload = {
        "username": username,
        "expires_at": int(time.time()) + AUTH_SESSION_SECONDS,
    }
    payload_bytes = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    encoded_payload = _base64url_encode(payload_bytes)
    signature = hmac.new(
        AUTH_SECRET.encode("utf-8"),
        encoded_payload.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return f"{encoded_payload}.{_base64url_encode(signature)}"


def get_session_payload(token: str) -> Optional[Dict[str, Any]]:
    if not token or "." not in token:
        return None

    encoded_payload, supplied_signature = token.rsplit(".", 1)
    expected_signature = hmac.new(
        AUTH_SECRET.encode("utf-8"),
        encoded_payload.encode("ascii"),
        hashlib.sha256,
    ).digest()

    try:
        decoded_signature = _base64url_decode(supplied_signature)
        if not hmac.compare_digest(decoded_signature, expected_signature):
            return None

        payload = json.loads(_base64url_decode(encoded_payload))
    except Exception:
        return None

    if int(payload.get("expires_at", 0)) < int(time.time()):
        return None

    username = payload.get("username")
    if not isinstance(username, str):
        return None
    user_context = db.get_user_context(username)
    if user_context is None:
        return None
    return {**payload, **user_context}


def verify_session_token(token: str) -> bool:
    return get_session_payload(token) is not None


def authenticated_user_context(request: Request) -> Optional[Dict[str, Any]]:
    return get_session_payload(request.cookies.get(AUTH_COOKIE_NAME, ""))


def is_authenticated(request: Request) -> bool:
    return verify_session_token(request.cookies.get(AUTH_COOKIE_NAME, ""))


def require_auth(request: Request) -> Dict[str, Any]:
    user_context = authenticated_user_context(request)
    if user_context is None:
        raise HTTPException(status_code=401, detail="Login required")
    return user_context


@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    if not is_authenticated(request):
        return RedirectResponse(url="/login", status_code=303)
    return INDEX_HTML


@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    if is_authenticated(request):
        return RedirectResponse(url="/", status_code=303)
    return LOGIN_HTML


@app.get("/family", response_class=HTMLResponse)
async def family_management(request: Request):
    if not is_authenticated(request):
        return RedirectResponse(url="/login", status_code=303)
    return FAMILY_MANAGEMENT_HTML


@app.post("/api/login")
async def login(payload: LoginRequest, response: Response):
    user = db.authenticate_user(payload.username, payload.password)
    if user is None:
        raise HTTPException(status_code=401, detail="Invalid username or password")

    response.set_cookie(
        key=AUTH_COOKIE_NAME,
        value=create_session_token(user["username"]),
        max_age=AUTH_SESSION_SECONDS,
        httponly=True,
        samesite="lax",
    )
    return {"success": True, "user": user}


@app.post("/api/register")
async def register(payload: RegisterRequest, response: Response):
    if payload.invite_code:
        result = db.create_user_with_invite(
            payload.username,
            payload.password,
            payload.invite_code,
            display_name=payload.display_name,
        )
    else:
        result = db.create_user_with_family(
            payload.username,
            payload.password,
            display_name=payload.display_name,
            family_name=payload.family_name,
        )
    if not result.get("success"):
        raise HTTPException(status_code=400, detail=result.get("error", "Registration failed"))
    response.set_cookie(
        key=AUTH_COOKIE_NAME,
        value=create_session_token(result["username"]),
        max_age=AUTH_SESSION_SECONDS,
        httponly=True,
        samesite="lax",
    )
    return result


@app.post("/api/logout")
async def logout(response: Response):
    response.delete_cookie(AUTH_COOKIE_NAME)
    return {"success": True}


@app.get("/api/family/members")
async def list_family_members(request: Request):
    user = require_auth(request)
    members = db.get_family_members(user["family_id"])
    return {"success": True, "members": members, "current_user": user["username"]}


@app.get("/api/family/invites")
async def list_family_invites(request: Request):
    user = require_auth(request)
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Only family admins can view invites")
    return {"success": True, "invites": db.get_family_invites(user["family_id"])}


@app.post("/api/family/invites")
async def create_family_invite(payload: FamilyInviteCreateRequest, request: Request):
    user = require_auth(request)
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Only family admins can create invites")
    result = db.create_family_invite(
        user["family_id"],
        user["username"],
        role=payload.role,
    )
    if not result.get("success"):
        raise HTTPException(status_code=400, detail=result.get("error", "Could not create invite"))
    return result


@app.post("/api/family/members")
async def create_family_member(payload: FamilyMemberCreateRequest, request: Request):
    user = require_auth(request)
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Only family admins can add members")
    result = db.create_user_in_family(
        payload.username,
        payload.password,
        user["family_id"],
        display_name=payload.display_name,
        role=payload.role,
    )
    if not result.get("success"):
        raise HTTPException(status_code=400, detail=result.get("error", "Could not add family member"))
    return result


@app.delete("/api/family/members/{username}")
async def remove_family_member(username: str, request: Request):
    user = require_auth(request)
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Only family admins can remove members")
    if username.lower() == user["username"].lower():
        raise HTTPException(status_code=400, detail="Cannot remove yourself from the family")
    
    conn = db.get_connection()
    try:
        conn.execute(
            "DELETE FROM family_members WHERE family_id = ? AND username = ?",
            (user["family_id"], username.lower()),
        )
        conn.commit()
        return {"success": True, "removed_username": username}
    finally:
        conn.close()


@app.get("/api/dashboard")
async def dashboard(request: Request):
    user = require_auth(request)
    return {
        **db.get_dashboard_snapshot(username=user["username"], family_id=user["family_id"]),
        "current_user": user,
    }


@app.get("/api/search")
async def semantic_search(q: str, request: Request):
    user = require_auth(request)
    return {
        "success": True,
        "query": q,
        "results": db.semantic_search(q, username=user["username"], family_id=user["family_id"]),
    }


@app.delete("/api/memories/{memory_id}", response_model=DeleteResponse)
async def delete_memory(memory_id: int, request: Request):
    user = require_auth(request)
    deleted = db.delete_memory_by_id(memory_id, username=user["username"], family_id=user["family_id"])
    if not deleted:
        raise HTTPException(status_code=404, detail="Memory not found")

    return DeleteResponse(success=True, deleted_id=memory_id, deleted_type="memory")


@app.delete("/api/reminders/{reminder_id}", response_model=DeleteResponse)
async def delete_reminder(reminder_id: int, request: Request):
    user = require_auth(request)
    deleted = db.delete_reminder_by_id(reminder_id, username=user["username"], family_id=user["family_id"])
    if not deleted:
        raise HTTPException(status_code=404, detail="Reminder not found")

    return DeleteResponse(success=True, deleted_id=reminder_id, deleted_type="reminder")


@app.post("/api/reminders/{reminder_id}/done")
async def complete_reminder(reminder_id: int, request: Request):
    user = require_auth(request)
    db.mark_reminders_done([reminder_id], username=user["username"], family_id=user["family_id"])
    return {"success": True, "completed_id": reminder_id}


@app.get("/api/reminders/due")
async def due_reminders(request: Request):
    user = require_auth(request)
    reminders = db.get_due_time_reminders(username=user["username"], family_id=user["family_id"])
    return {"success": True, "reminders": reminders}


@app.post("/chat", response_model=ChatResponse)
async def chat(request: Request, chat_request: ChatRequest):
    user = require_auth(request)
    username = user["username"]
    family_id = user["family_id"]
    raw_text = chat_request.text
    mode = normalize_mode(chat_request.mode)

    pending_response = handle_pending_location_confirmation(raw_text, username=username)
    if pending_response is not None:
        return pending_response

    pending_response = handle_pending_reminder_task_confirmation(raw_text, username=username)
    if pending_response is not None:
        return pending_response

    pending_response = handle_pending_reminder_duration(raw_text, username=username)
    if pending_response is not None:
        return pending_response

    pending_response = handle_pending_triggered_reminders(raw_text, username=username)
    if pending_response is not None:
        return pending_response

    if mode == "auto":
        safety_issue = pre_extraction_safety_issue(raw_text)
        if safety_issue:
            return ChatResponse(
                reply=safety_issue,
                intent="UNKNOWN",
                mode=mode,
            )

    forced_intent = MODE_TO_INTENT.get(mode)

    extracted, error = extract_intent(raw_text, forced_intent=forced_intent)

    if error or extracted is None:
        return ChatResponse(
            reply=f"Error: {error or 'Failed to parse input'}",
            intent="UNKNOWN",
            mode=mode,
        )

    intent = forced_intent or extracted.get("intent", "UNKNOWN")
    confidence = extracted.get("confidence", 0)

    if mode == "auto" and confidence < MIN_CONFIDENCE:
        return ChatResponse(
            reply="I'm not quite sure I understood. Could you rephrase that?",
            intent=intent,
            mode=mode,
        )

    if mode != "auto" and missing_fields_for_intent(intent, extracted):
        return ChatResponse(
            reply=missing_fields_reply(intent),
            intent=intent,
            mode=mode,
        )

    safety_issue = semantic_safety_issue(intent, extracted)
    if safety_issue:
        return ChatResponse(
            reply=safety_issue,
            intent=intent,
            mode=mode,
        )

    if intent == "STORE_LOCATION":
        result = handle_store_location(extracted, raw_text, username=username, family_id=family_id)
    elif intent == "QUERY_LOCATION":
        result = handle_query_location(extracted, username=username, family_id=family_id)
    elif intent == "QUERY_OBJECTS_IN_LOCATION":
        result = handle_query_objects_in_location(extracted, username=username, family_id=family_id)
    elif intent == "STORE_REMINDER":
        result = handle_store_reminder(extracted, raw_text, username=username, family_id=family_id)
    elif intent == "QUERY_REMINDER":
        result = handle_query_reminder(extracted, username=username, family_id=family_id)
    elif intent == "UPDATE":
        result = handle_update(extracted, raw_text, username=username, family_id=family_id)
    elif intent == "DELETE":
        result = handle_delete(extracted, raw_text, username=username, family_id=family_id)
    else:
        result = handle_unknown(extracted)

    if intent == "STORE_LOCATION" and (
        result.get("requires_duplicate_confirmation") or result.get("requires_similar_confirmation")
    ):
        _set_pending(
            PENDING_LOCATION_CONFIRMATIONS,
            username,
            {
                "extracted": extracted,
                "raw_text": raw_text,
                "mode": mode,
                "duplicate_object": result.get("object"),
                "similar_memories": result.get("similar_memories"),
                "username": username,
                "family_id": family_id,
            },
        )
    elif intent == "STORE_REMINDER" and result.get("requires_task_confirmation"):
        _clear_pending(PENDING_REMINDER_DURATIONS, username)
        _clear_pending(PENDING_TRIGGERED_REMINDERS_BY_USER, username)
        _clear_pending(PENDING_LOCATION_CONFIRMATIONS, username)
        # Reuse the reminder-duration pending slot shape with a distinct marker for task duplicate choices.
        _set_pending(
            PENDING_REMINDER_TASK_CONFIRMATIONS,
            username,
            {
                "extracted": extracted,
                "raw_text": raw_text,
                "mode": mode,
                "username": username,
                "family_id": family_id,
                "assigned_to_username": result.get("assigned_to_username"),
            },
        )
    elif intent == "STORE_REMINDER" and result.get("requires_duration_confirmation"):
        _clear_pending(PENDING_TRIGGERED_REMINDERS_BY_USER, username)
        _set_pending(
            PENDING_REMINDER_DURATIONS,
            username,
            {
                "reminder_ids": result.get("reminder_ids", []),
                "items": result.get("items", []),
                "trigger_value": result.get("trigger_value"),
                "mode": mode,
                "username": username,
                "family_id": family_id,
            },
        )
    elif intent == "QUERY_REMINDER" and result.get("trigger_value") and result.get("reminders"):
        reminder_ids = [
            reminder["id"]
            for reminder in result.get("reminders", [])
            if reminder.get("scope") != "once"
        ]
        if reminder_ids:
            _set_pending(
                PENDING_TRIGGERED_REMINDERS_BY_USER,
                username,
                {
                    "reminder_ids": reminder_ids,
                    "trigger_value": result.get("trigger_value"),
                    "mode": mode,
                    "username": username,
                    "family_id": family_id,
                },
            )
        else:
            _clear_pending(PENDING_TRIGGERED_REMINDERS_BY_USER, username)
    elif intent != "QUERY_REMINDER":
        _clear_pending(PENDING_TRIGGERED_REMINDERS_BY_USER, username)

    reply = generate_response(result, intent)
    has_keepable_triggered_reminders = any(
        reminder.get("scope") != "once"
        for reminder in result.get("reminders", [])
    )
    if intent == "QUERY_REMINDER" and result.get("trigger_value") and has_keepable_triggered_reminders:
        reply = f"{reply}\nReply 'done' to complete these reminders, or 'keep' to leave them active."

    return ChatResponse(reply=reply, intent=intent, mode=mode)


@app.get("/health")
async def health_check():
    return {"status": "ok"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
