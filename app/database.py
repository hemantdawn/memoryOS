import sqlite3
import json
import re
import hashlib
import hmac
import os
import secrets
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict, Any
from app.config import AUTH_PASSWORD, AUTH_USERNAME, DB_PATH

BASE_DIR = Path(__file__).resolve().parent
FAMILY_OWNER_ALIASES = {
    "mom": "mom",
    "moms": "mom",
    "mother": "mom",
    "mothers": "mom",
    "dad": "dad",
    "dads": "dad",
    "father": "dad",
    "fathers": "dad",
    "sister": "sister",
    "sisters": "sister",
    "brother": "brother",
    "brothers": "brother",
    "wife": "wife",
    "wifes": "wife",
    "husband": "husband",
    "husbands": "husband",
}


def get_connection() -> sqlite3.Connection:
    db_parent = Path(DB_PATH).expanduser().parent
    if str(db_parent) not in {"", "."}:
        db_parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with (BASE_DIR / "schema.sql").open("r", encoding="utf-8") as f:
        schema = f.read()
    conn = get_connection()
    conn.executescript(schema)
    _bootstrap_default_user_and_family(conn)
    _ensure_location_memory_owner_columns(conn)
    _ensure_reminder_lifecycle_columns(conn)
    _ensure_family_invites_table(conn)
    _ensure_pending_actions_table(conn)
    conn.commit()
    conn.close()


def hash_password(password: str, salt: Optional[bytes] = None) -> str:
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000)
    return f"pbkdf2_sha256${salt.hex()}${digest.hex()}"


def verify_password(password: str, password_hash: str) -> bool:
    try:
        algorithm, salt_hex, digest_hex = password_hash.split("$", 2)
    except ValueError:
        return False
    if algorithm != "pbkdf2_sha256":
        return False
    expected = hash_password(password, bytes.fromhex(salt_hex))
    return hmac.compare_digest(expected, password_hash)


def _bootstrap_default_user_and_family(conn: sqlite3.Connection) -> None:
    user = conn.execute(
        "SELECT username FROM users WHERE username = ?",
        (AUTH_USERNAME,),
    ).fetchone()
    if user is None:
        conn.execute(
            "INSERT INTO users (username, password_hash, display_name) VALUES (?, ?, ?)",
            (AUTH_USERNAME, hash_password(AUTH_PASSWORD), AUTH_USERNAME),
        )

    family = conn.execute(
        """
        SELECT f.id
        FROM families f
        JOIN family_members fm ON fm.family_id = f.id
        WHERE fm.username = ?
        ORDER BY f.id ASC
        LIMIT 1
        """,
        (AUTH_USERNAME,),
    ).fetchone()
    if family is None:
        cursor = conn.execute(
            "INSERT INTO families (name, created_by_username) VALUES (?, ?)",
            ("Default Family", AUTH_USERNAME),
        )
        family_id = cursor.lastrowid
        conn.execute(
            "INSERT INTO family_members (family_id, username, role) VALUES (?, ?, 'admin')",
            (family_id, AUTH_USERNAME),
        )


def create_user_with_family(username: str, password: str, display_name: Optional[str] = None,
                            family_name: Optional[str] = None) -> Dict[str, Any]:
    username = username.strip().lower()
    display_name = (display_name or username).strip() or username
    family_name = (family_name or f"{display_name}'s Family").strip()
    if not username or not password:
        return {"success": False, "error": "Username and password are required"}

    conn = get_connection()
    try:
        existing = conn.execute(
            "SELECT 1 FROM users WHERE username = ?",
            (username,),
        ).fetchone()
        if existing:
            return {"success": False, "error": "Username already exists"}

        conn.execute(
            "INSERT INTO users (username, password_hash, display_name) VALUES (?, ?, ?)",
            (username, hash_password(password), display_name),
        )
        cursor = conn.execute(
            "INSERT INTO families (name, created_by_username) VALUES (?, ?)",
            (family_name, username),
        )
        family_id = cursor.lastrowid
        conn.execute(
            "INSERT INTO family_members (family_id, username, role) VALUES (?, ?, 'admin')",
            (family_id, username),
        )
        conn.commit()
        return {"success": True, "username": username, "family_id": family_id}
    finally:
        conn.close()


def create_user_in_family(username: str, password: str, family_id: int,
                          display_name: Optional[str] = None, role: str = "member") -> Dict[str, Any]:
    username = username.strip().lower()
    display_name = (display_name or username).strip() or username
    if role not in {"admin", "member"}:
        role = "member"
    if not username or not password:
        return {"success": False, "error": "Username and password are required"}

    conn = get_connection()
    try:
        family = conn.execute("SELECT id FROM families WHERE id = ?", (family_id,)).fetchone()
        if family is None:
            return {"success": False, "error": "Family not found"}
        existing = conn.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone()
        if existing:
            return {"success": False, "error": "Username already exists"}

        conn.execute(
            "INSERT INTO users (username, password_hash, display_name) VALUES (?, ?, ?)",
            (username, hash_password(password), display_name),
        )
        conn.execute(
            "INSERT INTO family_members (family_id, username, role) VALUES (?, ?, ?)",
            (family_id, username, role),
        )
        conn.commit()
        return {"success": True, "username": username, "family_id": family_id}
    finally:
        conn.close()


def _ensure_family_invites_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS family_invites (
            id                  INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id           INTEGER NOT NULL REFERENCES families(id),
            code                TEXT NOT NULL UNIQUE,
            role                TEXT NOT NULL DEFAULT 'member' CHECK(role IN ('admin','member')),
            created_by_username TEXT NOT NULL REFERENCES users(username),
            claimed_by_username TEXT REFERENCES users(username),
            created_at          DATETIME DEFAULT CURRENT_TIMESTAMP,
            expires_at          DATETIME,
            claimed_at          DATETIME
        )
        """
    )


def _ensure_pending_actions_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS pending_actions (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            username   TEXT NOT NULL,
            type       TEXT NOT NULL,
            payload    TEXT NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            expires_at DATETIME,
            UNIQUE(username, type)
        )
        """
    )


def _new_invite_code() -> str:
    return secrets.token_urlsafe(6).replace("-", "").replace("_", "")[:8].upper()


def create_family_invite(family_id: int, created_by_username: str,
                         role: str = "member", expires_at: Optional[str] = None) -> Dict[str, Any]:
    if role not in {"admin", "member"}:
        role = "member"

    conn = get_connection()
    try:
        family = conn.execute("SELECT id FROM families WHERE id = ?", (family_id,)).fetchone()
        if family is None:
            return {"success": False, "error": "Family not found"}

        for _ in range(5):
            code = _new_invite_code()
            try:
                cursor = conn.execute(
                    """
                    INSERT INTO family_invites (family_id, code, role, created_by_username, expires_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (family_id, code, role, created_by_username, expires_at),
                )
                conn.commit()
                return {
                    "success": True,
                    "invite_id": cursor.lastrowid,
                    "code": code,
                    "family_id": family_id,
                    "role": role,
                    "expires_at": expires_at,
                }
            except sqlite3.IntegrityError:
                continue

        return {"success": False, "error": "Could not generate a unique invite code"}
    finally:
        conn.close()


def get_family_invites(family_id: int, include_claimed: bool = False) -> List[Dict[str, Any]]:
    conn = get_connection()
    query = "SELECT * FROM family_invites WHERE family_id = ?"
    params: List[Any] = [family_id]
    if not include_claimed:
        query += " AND claimed_at IS NULL"
    query += " ORDER BY created_at DESC, id DESC"
    rows = conn.execute(query, params).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def create_user_with_invite(username: str, password: str, invite_code: str,
                            display_name: Optional[str] = None) -> Dict[str, Any]:
    username = username.strip().lower()
    display_name = (display_name or username).strip() or username
    code = re.sub(r"\s+", "", invite_code or "").upper()
    if not username or not password or not code:
        return {"success": False, "error": "Username, password, and invite code are required"}

    conn = get_connection()
    try:
        invite = conn.execute(
            """
            SELECT *
            FROM family_invites
            WHERE UPPER(code) = ?
              AND claimed_at IS NULL
              AND (expires_at IS NULL OR datetime(expires_at) >= datetime('now'))
            LIMIT 1
            """,
            (code,),
        ).fetchone()
        if invite is None:
            return {"success": False, "error": "Invite code is invalid or expired"}

        existing = conn.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone()
        if existing:
            return {"success": False, "error": "Username already exists"}

        conn.execute(
            "INSERT INTO users (username, password_hash, display_name) VALUES (?, ?, ?)",
            (username, hash_password(password), display_name),
        )
        conn.execute(
            "INSERT INTO family_members (family_id, username, role) VALUES (?, ?, ?)",
            (invite["family_id"], username, invite["role"]),
        )
        conn.execute(
            "UPDATE family_invites SET claimed_by_username = ?, claimed_at = CURRENT_TIMESTAMP WHERE id = ?",
            (username, invite["id"]),
        )
        conn.commit()
        return {
            "success": True,
            "username": username,
            "family_id": invite["family_id"],
            "role": invite["role"],
        }
    finally:
        conn.close()


def upsert_pending_action(username: str, action_type: str, payload: Dict[str, Any],
                          expires_at: Optional[str] = None) -> None:
    conn = get_connection()
    payload_json = json.dumps(payload)
    try:
        conn.execute(
            """
            INSERT INTO pending_actions (username, type, payload, expires_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(username, type) DO UPDATE SET
                payload = excluded.payload,
                expires_at = excluded.expires_at,
                updated_at = CURRENT_TIMESTAMP
            """,
            (username, action_type, payload_json, expires_at),
        )
        conn.commit()
    finally:
        conn.close()


def get_pending_action(username: str, action_type: str) -> Optional[Dict[str, Any]]:
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT payload
            FROM pending_actions
            WHERE username = ?
              AND type = ?
              AND (expires_at IS NULL OR datetime(expires_at) >= datetime('now'))
            LIMIT 1
            """,
            (username, action_type),
        ).fetchone()
        if row is None:
            conn.execute(
                """
                DELETE FROM pending_actions
                WHERE username = ?
                  AND type = ?
                  AND expires_at IS NOT NULL
                  AND datetime(expires_at) < datetime('now')
                """,
                (username, action_type),
            )
            conn.commit()
            return None
        return json.loads(row["payload"])
    finally:
        conn.close()


def clear_pending_action(username: str, action_type: str) -> None:
    conn = get_connection()
    try:
        conn.execute(
            "DELETE FROM pending_actions WHERE username = ? AND type = ?",
            (username, action_type),
        )
        conn.commit()
    finally:
        conn.close()


def clear_pending_actions(username: Optional[str] = None) -> None:
    conn = get_connection()
    try:
        if username is None:
            conn.execute("DELETE FROM pending_actions")
        else:
            conn.execute("DELETE FROM pending_actions WHERE username = ?", (username,))
        conn.commit()
    finally:
        conn.close()


def authenticate_user(username: str, password: str) -> Optional[Dict[str, Any]]:
    username = username.strip().lower()
    conn = get_connection()
    row = conn.execute(
        """
        SELECT u.username, u.password_hash, u.display_name, f.id AS family_id, f.name AS family_name, fm.role
        FROM users u
        JOIN family_members fm ON fm.username = u.username
        JOIN families f ON f.id = fm.family_id
        WHERE u.username = ?
        ORDER BY f.id ASC
        LIMIT 1
        """,
        (username,),
    ).fetchone()
    conn.close()
    if row is None or not verify_password(password, row["password_hash"]):
        return None
    return {
        "username": row["username"],
        "display_name": row["display_name"],
        "family_id": row["family_id"],
        "family_name": row["family_name"],
        "role": row["role"],
    }


def get_user_context(username: str) -> Optional[Dict[str, Any]]:
    conn = get_connection()
    row = conn.execute(
        """
        SELECT u.username, u.display_name, f.id AS family_id, f.name AS family_name, fm.role
        FROM users u
        JOIN family_members fm ON fm.username = u.username
        JOIN families f ON f.id = fm.family_id
        WHERE u.username = ?
        ORDER BY f.id ASC
        LIMIT 1
        """,
        (username,),
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def find_family_member(identifier: str, family_id: Optional[int]) -> Optional[Dict[str, Any]]:
    if family_id is None:
        return None
    cleaned = identifier.strip().lower()
    conn = get_connection()
    row = conn.execute(
        """
        SELECT u.username, u.display_name
        FROM users u
        JOIN family_members fm ON fm.username = u.username
        WHERE fm.family_id = ?
          AND (LOWER(u.username) = LOWER(?) OR LOWER(u.display_name) = LOWER(?))
        LIMIT 1
        """,
        (family_id, cleaned, cleaned),
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def get_family_members(family_id: Optional[int]) -> List[Dict[str, Any]]:
    if family_id is None:
        return []
    conn = get_connection()
    rows = conn.execute(
        """
        SELECT u.username, u.display_name, fm.role, fm.joined_at
        FROM family_members fm
        JOIN users u ON u.username = fm.username
        WHERE fm.family_id = ?
        ORDER BY fm.role ASC, u.display_name ASC
        """,
        (family_id,),
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def _ensure_location_memory_owner_columns(conn: sqlite3.Connection) -> None:
    columns = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(location_memories)").fetchall()
    }

    if "owner" not in columns:
        conn.execute("ALTER TABLE location_memories ADD COLUMN owner TEXT")
    if "object_type" not in columns:
        conn.execute("ALTER TABLE location_memories ADD COLUMN object_type TEXT")
    if "username" not in columns:
        conn.execute("ALTER TABLE location_memories ADD COLUMN username TEXT")
        conn.execute(
            "UPDATE location_memories SET username = ? WHERE username IS NULL",
            (AUTH_USERNAME,),
        )
    if "family_id" not in columns:
        conn.execute("ALTER TABLE location_memories ADD COLUMN family_id INTEGER")
    if "visibility" not in columns:
        conn.execute("ALTER TABLE location_memories ADD COLUMN visibility TEXT DEFAULT 'private'")

    default_family = conn.execute(
        "SELECT family_id FROM family_members WHERE username = ? ORDER BY family_id ASC LIMIT 1",
        (AUTH_USERNAME,),
    ).fetchone()
    default_family_id = default_family["family_id"] if default_family else None
    if default_family_id is not None:
        conn.execute(
            "UPDATE location_memories SET family_id = ? WHERE family_id IS NULL",
            (default_family_id,),
        )
    conn.execute(
        "UPDATE location_memories SET visibility = 'shared' WHERE visibility IS NULL",
    )

    rows = conn.execute(
        "SELECT id, object_name FROM location_memories WHERE object_type IS NULL"
    ).fetchall()
    for row in rows:
        identity = parse_object_identity(row["object_name"])
        conn.execute(
            "UPDATE location_memories SET object_name = ?, owner = ?, object_type = ? WHERE id = ?",
            (
                identity["display_name"],
                identity["owner"],
                identity["object_type"],
                row["id"],
            )
        )


def _ensure_reminder_lifecycle_columns(conn: sqlite3.Connection) -> None:
    columns = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(reminders)").fetchall()
    }

    if "scope" not in columns:
        conn.execute("ALTER TABLE reminders ADD COLUMN scope TEXT DEFAULT 'unspecified'")
    if "expires_at" not in columns:
        conn.execute("ALTER TABLE reminders ADD COLUMN expires_at DATETIME")
    if "last_triggered_at" not in columns:
        conn.execute("ALTER TABLE reminders ADD COLUMN last_triggered_at DATETIME")
    if "username" not in columns:
        conn.execute("ALTER TABLE reminders ADD COLUMN username TEXT")
        conn.execute(
            "UPDATE reminders SET username = ? WHERE username IS NULL",
            (AUTH_USERNAME,),
        )
    if "family_id" not in columns:
        conn.execute("ALTER TABLE reminders ADD COLUMN family_id INTEGER")
    if "assigned_to_username" not in columns:
        conn.execute("ALTER TABLE reminders ADD COLUMN assigned_to_username TEXT")

    default_family = conn.execute(
        "SELECT family_id FROM family_members WHERE username = ? ORDER BY family_id ASC LIMIT 1",
        (AUTH_USERNAME,),
    ).fetchone()
    default_family_id = default_family["family_id"] if default_family else None
    if default_family_id is not None:
        conn.execute(
            "UPDATE reminders SET family_id = ? WHERE family_id IS NULL",
            (default_family_id,),
        )
    conn.execute(
        "UPDATE reminders SET assigned_to_username = username WHERE assigned_to_username IS NULL",
    )
    conn.execute(
        "UPDATE reminders SET trigger_value = 'going to gym' WHERE LOWER(trigger_value) IN ('next workout', 'workout')",
    )


def parse_object_identity(object_name: str) -> Dict[str, Optional[str]]:
    cleaned = " ".join(object_name.strip().split())
    lowered = cleaned.lower()
    lowered = lowered.replace("’", "'")

    family_match = re_match_owner(lowered)
    if family_match:
        owner, object_type = family_match
        return {
            "owner": owner,
            "object_type": object_type,
            "display_name": f"{owner}'s {object_type}",
        }

    self_match = re_match_self_owned(lowered)
    if self_match:
        return {
            "owner": None,
            "object_type": self_match,
            "display_name": self_match,
        }

    return {
        "owner": None,
        "object_type": lowered,
        "display_name": lowered,
    }


def re_match_owner(value: str) -> Optional[tuple]:
    import re

    match = re.match(
        r"^(?:my\s+)?(?P<owner>mom'?s?|mother'?s?|dad'?s?|father'?s?|sister'?s?|brother'?s?|wife'?s?|husband'?s?)\s+(?P<object>.+)$",
        value,
        flags=re.IGNORECASE,
    )
    if not match:
        return None

    raw_owner = match.group("owner").replace("'", "")
    owner = FAMILY_OWNER_ALIASES.get(raw_owner)
    object_type = match.group("object").strip()

    if not owner or not object_type:
        return None

    return owner, object_type


def re_match_self_owned(value: str) -> Optional[str]:
    import re

    match = re.match(r"^(?:my|mine)\s+(?P<object>.+)$", value, flags=re.IGNORECASE)
    if not match:
        return None
    return match.group("object").strip() or None


def upsert_place(name: str, place_type: str, parent_id: Optional[int] = None, aliases: List[str] = None) -> int:
    conn = get_connection()
    cursor = conn.cursor()

    aliases_json = json.dumps(aliases or [])

    cursor.execute(
        "SELECT id FROM places WHERE LOWER(name) = LOWER(?) AND (parent_id = ? OR (parent_id IS NULL AND ? IS NULL))",
        (name, parent_id, parent_id)
    )
    row = cursor.fetchone()
    if row:
        conn.close()
        return row["id"]

    cursor.execute(
        "INSERT INTO places (name, type, parent_id, aliases) VALUES (?, ?, ?, ?)",
        (name, place_type, parent_id, aliases_json)
    )
    conn.commit()
    place_id = cursor.lastrowid
    conn.close()
    return place_id


def parse_location_chain(location_chain: List[str]) -> Optional[int]:
    if not location_chain:
        return None

    type_hierarchy = ["container", "furniture", "zone", "room", "home"]
    parent_id = None

    for reversed_index, location in enumerate(reversed(location_chain)):
        inner_index = len(location_chain) - 1 - reversed_index
        inferred_type = type_hierarchy[inner_index] if inner_index < len(type_hierarchy) else "zone"
        parent_id = upsert_place(location, inferred_type, parent_id)

    return parent_id


def _append_username_filter(query: str, params: List[Any], username: Optional[str]) -> str:
    if username is None:
        return query
    params.append(username)
    return query + " AND username = ?"


def _append_memory_scope_filter(query: str, params: List[Any], username: Optional[str],
                                family_id: Optional[int]) -> str:
    if username is None:
        return query
    if family_id is None:
        params.append(username)
        return query + " AND username = ?"
    params.extend([username, family_id])
    return query + " AND (username = ? OR (family_id = ? AND visibility = 'shared'))"


def _append_family_filter(query: str, params: List[Any], family_id: Optional[int]) -> str:
    if family_id is None:
        return query
    params.append(family_id)
    return query + " AND family_id = ?"


def upsert_memory(object_name: str, location_chain: List[str], context_note: Optional[str],
                  confidence: float, raw_utterance: str, object_aliases: List[str] = None,
                  username: Optional[str] = None, family_id: Optional[int] = None,
                  visibility: str = "shared") -> Dict[str, Any]:
    conn = get_connection()
    cursor = conn.cursor()

    place_id = parse_location_chain(location_chain)
    aliases_json = json.dumps(object_aliases or [])
    identity = parse_object_identity(object_name)
    display_name = identity["display_name"] or object_name
    owner = identity["owner"]
    object_type = identity["object_type"]

    if object_type:
        query = """
            SELECT id, place_id FROM location_memories
            WHERE LOWER(COALESCE(object_type, object_name)) = LOWER(?)
              AND COALESCE(owner, '') = COALESCE(?, '')
              AND is_active = 1
        """
        params: List[Any] = [object_type, owner]
        query = _append_memory_scope_filter(query, params, username, family_id)
        cursor.execute(query, params)
    else:
        query = "SELECT id, place_id FROM location_memories WHERE LOWER(object_name) = LOWER(?) AND is_active = 1"
        params = [display_name]
        query = _append_memory_scope_filter(query, params, username, family_id)
        cursor.execute(query, params)
    existing = cursor.fetchone()

    if existing:
        cursor.execute(
            "INSERT INTO memory_history (memory_id, action, old_place_id) VALUES (?, 'updated', ?)",
            (existing["id"], existing["place_id"])
        )
        cursor.execute(
            """UPDATE location_memories
               SET place_id = ?, context_note = ?, confidence = ?, last_confirmed_at = CURRENT_TIMESTAMP,
                   object_name = ?, owner = ?, object_type = ?, object_aliases = ?, raw_utterance = ?,
                   family_id = ?, visibility = ?
               WHERE id = ?""",
            (place_id, context_note, confidence, display_name, owner, object_type, aliases_json, raw_utterance, family_id, visibility, existing["id"])
        )
        memory_id = existing["id"]
    else:
        cursor.execute(
            """INSERT INTO location_memories
               (username, family_id, visibility, object_name, owner, object_type, place_id, context_note, confidence, object_aliases, raw_utterance)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (username, family_id, visibility, display_name, owner, object_type, place_id, context_note, confidence, aliases_json, raw_utterance)
        )
        cursor.execute(
            "INSERT INTO memory_history (memory_id, action) VALUES (?, 'created')",
            (cursor.lastrowid,)
        )
        memory_id = cursor.lastrowid

    conn.commit()
    conn.close()

    return {"memory_id": memory_id, "place_id": place_id, "object_name": display_name}


def get_active_memory_by_object(object_name: str, username: Optional[str] = None,
                                family_id: Optional[int] = None) -> Optional[Dict[str, Any]]:
    conn = get_connection()
    cursor = conn.cursor()
    identity = parse_object_identity(object_name)
    owner = identity["owner"]
    object_type = identity["object_type"]

    if object_type:
        query = """
            SELECT id, username, family_id, visibility, object_name, owner, object_type, object_aliases, place_id, context_note, confidence,
                   stored_at, last_confirmed_at, is_active, raw_utterance
            FROM location_memories
            WHERE LOWER(COALESCE(object_type, object_name)) = LOWER(?)
              AND COALESCE(owner, '') = COALESCE(?, '')
              AND is_active = 1
        """
        params: List[Any] = [object_type, owner]
        query = _append_memory_scope_filter(query, params, username, family_id)
        query += " LIMIT 1"
        cursor.execute(query, params)
    else:
        query = """
            SELECT id, username, family_id, visibility, object_name, owner, object_type, object_aliases, place_id, context_note, confidence,
                   stored_at, last_confirmed_at, is_active, raw_utterance
            FROM location_memories
            WHERE LOWER(object_name) = LOWER(?) AND is_active = 1
        """
        params = [object_name]
        query = _append_memory_scope_filter(query, params, username, family_id)
        query += " LIMIT 1"
        cursor.execute(query, params)
    row = cursor.fetchone()

    if row is None:
        conn.close()
        return None

    location_chain = _load_place_chain(row["place_id"], conn)
    result = {
        "id": row["id"],
        "username": row["username"],
        "family_id": row["family_id"],
        "visibility": row["visibility"],
        "object_name": row["object_name"],
        "owner": row["owner"],
        "object_type": row["object_type"],
        "object_aliases": json.loads(row["object_aliases"]),
        "location_chain": location_chain,
        "location_path": " > ".join(location_chain),
        "context_note": row["context_note"],
        "confidence": row["confidence"],
        "stored_at": row["stored_at"],
        "last_confirmed_at": row["last_confirmed_at"],
        "is_active": row["is_active"],
        "raw_utterance": row["raw_utterance"],
    }

    conn.close()
    return result


def find_similar_memories(object_name: str, limit: int = 3, username: Optional[str] = None,
                          family_id: Optional[int] = None) -> List[Dict[str, Any]]:
    conn = get_connection()
    cursor = conn.cursor()
    identity = parse_object_identity(object_name)
    object_type = identity["object_type"]
    owner = identity["owner"]

    if not object_type:
        conn.close()
        return []

    query = """
        SELECT id, username, family_id, visibility, object_name, owner, object_type, object_aliases, place_id, context_note, confidence,
               stored_at, last_confirmed_at, is_active, raw_utterance
        FROM location_memories
        WHERE LOWER(COALESCE(object_type, object_name)) = LOWER(?)
          AND COALESCE(owner, '') != COALESCE(?, '')
          AND is_active = 1
    """
    params: List[Any] = [object_type, owner]
    query = _append_memory_scope_filter(query, params, username, family_id)
    query += " ORDER BY last_confirmed_at DESC, stored_at DESC, id ASC LIMIT ?"
    params.append(limit)
    cursor.execute(query, params)

    results = []
    for row in cursor.fetchall():
        location_chain = _load_place_chain(row["place_id"], conn)
        results.append({
            "id": row["id"],
            "username": row["username"],
            "family_id": row["family_id"],
            "visibility": row["visibility"],
            "object_name": row["object_name"],
            "owner": row["owner"],
            "object_type": row["object_type"],
            "object_aliases": json.loads(row["object_aliases"]),
            "location_chain": location_chain,
            "location_path": " > ".join(location_chain),
            "context_note": row["context_note"],
            "confidence": row["confidence"],
            "stored_at": row["stored_at"],
            "last_confirmed_at": row["last_confirmed_at"],
            "is_active": row["is_active"],
            "raw_utterance": row["raw_utterance"],
        })

    conn.close()
    return results


def search_object(query: str, username: Optional[str] = None,
                  family_id: Optional[int] = None) -> List[Dict[str, Any]]:
    conn = get_connection()
    cursor = conn.cursor()

    sql = """
        SELECT lm.id, lm.username, lm.family_id, lm.visibility, lm.object_name, lm.owner, lm.object_type, lm.object_aliases, lm.context_note, lm.confidence,
               lm.place_id,
               lm.stored_at, lm.last_confirmed_at, lm.is_active, lm.raw_utterance,
               p.name as place_name, p.type as place_type,
               parent.name as parent_place_name
        FROM location_memories lm
        JOIN location_memories_fts ON lm.id = location_memories_fts.rowid
        LEFT JOIN places p ON lm.place_id = p.id
        LEFT JOIN places parent ON p.parent_id = parent.id
        WHERE location_memories_fts MATCH ? AND lm.is_active = 1
    """
    params: List[Any] = [query]
    if username is not None:
        if family_id is None:
            sql += " AND lm.username = ?"
            params.append(username)
        else:
            sql += " AND (lm.username = ? OR (lm.family_id = ? AND lm.visibility = 'shared'))"
            params.extend([username, family_id])
    sql += " ORDER BY bm25(location_memories_fts) DESC, lm.last_confirmed_at DESC LIMIT 3"
    cursor.execute(sql, params)

    results = []
    for row in cursor.fetchall():
        location_chain = _load_place_chain(row["place_id"], conn)
        results.append({
            "id": row["id"],
            "username": row["username"],
            "family_id": row["family_id"],
            "visibility": row["visibility"],
            "object_name": row["object_name"],
            "owner": row["owner"],
            "object_type": row["object_type"],
            "object_aliases": json.loads(row["object_aliases"]),
            "location_chain": location_chain,
            "location_path": " > ".join(location_chain),
            "context_note": row["context_note"],
            "confidence": row["confidence"],
            "stored_at": row["stored_at"],
            "last_confirmed_at": row["last_confirmed_at"],
            "place_name": row["place_name"],
            "place_type": row["place_type"],
            "parent_place_name": row["parent_place_name"]
        })

    conn.close()
    return results


LOCATION_STOPWORDS = {"my", "the", "a", "an", "in", "inside", "at", "on"}


def _normalize_location_text(value: str) -> str:
    lowered = value.lower().replace("’", "'")
    lowered = lowered.replace("livingroom", "living room")
    lowered = re.sub(r"\b(\w+)'s\b", r"\1", lowered)
    lowered = re.sub(r"[^a-z0-9]+", " ", lowered)
    return re.sub(r"\s+", " ", lowered).strip()


def _normalize_location_lookup(value: str) -> str:
    return "".join(_normalize_location_tokens(value))


def _normalize_location_tokens(value: str) -> List[str]:
    tokens = []
    for token in _normalize_location_text(value).split():
        if token in LOCATION_STOPWORDS:
            continue
        if len(token) > 3 and token.endswith("s"):
            token = token[:-1]
        tokens.append(token)
    return tokens


def _location_matches_query(location_query: str, location_value: str) -> bool:
    query_lookup = _normalize_location_lookup(location_query)
    location_lookup = _normalize_location_lookup(location_value)

    if query_lookup and (query_lookup in location_lookup or location_lookup in query_lookup):
        return True

    query_tokens = _normalize_location_tokens(location_query)
    location_tokens = _normalize_location_tokens(location_value)
    if not query_tokens:
        return False

    return all(token in location_tokens for token in query_tokens)


def search_objects_by_location(location_query: str, username: Optional[str] = None,
                               family_id: Optional[int] = None) -> List[Dict[str, Any]]:
    conn = get_connection()
    cursor = conn.cursor()

    query = """
        SELECT id, username, family_id, visibility, object_name, owner, object_type, object_aliases, place_id, context_note, confidence,
               stored_at, last_confirmed_at, is_active, raw_utterance
        FROM location_memories
        WHERE is_active = 1
    """
    params: List[Any] = []
    query = _append_memory_scope_filter(query, params, username, family_id)
    query += " ORDER BY last_confirmed_at DESC, stored_at DESC, id ASC"
    cursor.execute(query, params)

    results = []

    for row in cursor.fetchall():
        location_chain = _load_place_chain(row["place_id"], conn)
        location_path = " > ".join(location_chain)
        searchable_locations = [location_path, *location_chain]

        if any(_location_matches_query(location_query, location) for location in searchable_locations):
            results.append({
                "id": row["id"],
                "username": row["username"],
                "family_id": row["family_id"],
                "visibility": row["visibility"],
                "object_name": row["object_name"],
                "owner": row["owner"],
                "object_type": row["object_type"],
                "object_aliases": json.loads(row["object_aliases"]),
                "location_chain": location_chain,
                "location_path": location_path,
                "context_note": row["context_note"],
                "confidence": row["confidence"],
                "stored_at": row["stored_at"],
                "last_confirmed_at": row["last_confirmed_at"],
                "is_active": row["is_active"],
                "raw_utterance": row["raw_utterance"],
            })

    conn.close()
    return results


def insert_reminder(item: str, reason: Optional[str], trigger_type: Optional[str],
                    trigger_value: Optional[str], category: str = "other",
                    priority: int = 2, scope: str = "unspecified",
                    expires_at: Optional[str] = None,
                    username: Optional[str] = None, family_id: Optional[int] = None,
                    assigned_to_username: Optional[str] = None) -> int:
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(
        """INSERT INTO reminders (username, family_id, assigned_to_username, item, reason, trigger_type, trigger_value, category, priority, scope, expires_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (username, family_id, assigned_to_username or username, item, reason, trigger_type, trigger_value, category, priority, scope, expires_at)
    )
    conn.commit()
    reminder_id = cursor.lastrowid
    conn.close()
    return reminder_id


def get_reminders(include_done: bool = False, username: Optional[str] = None,
                  family_id: Optional[int] = None) -> List[Dict[str, Any]]:
    conn = get_connection()
    cursor = conn.cursor()

    query = "SELECT * FROM reminders WHERE 1=1"
    if not include_done:
        query += " AND done_at IS NULL"
        query += " AND (expires_at IS NULL OR datetime(expires_at) >= datetime('now'))"
    params: List[Any] = []
    if family_id is not None:
        query += " AND family_id = ?"
        params.append(family_id)
    elif username is not None:
        query += " AND username = ?"
        params.append(username)
    query += " ORDER BY priority ASC, created_at DESC, id ASC"

    cursor.execute(query, params)
    results = []
    for row in cursor.fetchall():
        results.append(dict(row))

    conn.close()
    return results


def get_reminders_filtered(trigger_type: Optional[str] = None,
                           trigger_value: Optional[str] = None,
                           include_done: bool = False,
                           username: Optional[str] = None,
                           family_id: Optional[int] = None) -> List[Dict[str, Any]]:
    conn = get_connection()
    cursor = conn.cursor()

    query = "SELECT * FROM reminders WHERE 1=1"
    params: List[Any] = []

    if not include_done:
        query += " AND done_at IS NULL"
        query += " AND (expires_at IS NULL OR datetime(expires_at) >= datetime('now'))"

    if family_id is not None:
        query += " AND family_id = ?"
        params.append(family_id)
    elif username is not None:
        query += " AND username = ?"
        params.append(username)

    if trigger_type:
        query += " AND trigger_type = ?"
        params.append(trigger_type)

    if trigger_value:
        query += " AND LOWER(trigger_value) = LOWER(?)"
        params.append(trigger_value)

    query += " ORDER BY priority ASC, created_at DESC, id ASC"

    cursor.execute(query, params)
    results = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return results


def _parse_time_trigger_minutes(value: Optional[str]) -> Optional[int]:
    if not isinstance(value, str):
        return None
    cleaned = value.strip().lower()
    match = re.match(r"^(?P<hour>\d{1,2})(?::(?P<minute>\d{2}))?\s*(?P<period>am|pm)?$", cleaned)
    if not match:
        return None

    hour = int(match.group("hour"))
    minute = int(match.group("minute") or 0)
    period = match.group("period")
    if not 0 <= minute <= 59:
        return None

    if period:
        if not 1 <= hour <= 12:
            return None
        if period == "am":
            hour = 0 if hour == 12 else hour
        else:
            hour = 12 if hour == 12 else hour + 12
    elif not 0 <= hour <= 23:
        return None

    return hour * 60 + minute


def _triggered_today(last_triggered_at: Optional[str], now: datetime) -> bool:
    if not last_triggered_at:
        return False
    try:
        parsed = datetime.fromisoformat(str(last_triggered_at).replace("Z", "+00:00"))
    except ValueError:
        return str(last_triggered_at).startswith(now.date().isoformat())
    return parsed.date() == now.date()


def get_due_time_reminders(username: str, family_id: Optional[int] = None,
                           now: Optional[datetime] = None) -> List[Dict[str, Any]]:
    now = now or datetime.now()
    current_minutes = now.hour * 60 + now.minute

    conn = get_connection()
    query = """
        SELECT *
        FROM reminders
        WHERE done_at IS NULL
          AND trigger_type = 'time'
          AND (expires_at IS NULL OR datetime(expires_at) >= datetime('now'))
          AND COALESCE(assigned_to_username, username) = ?
    """
    params: List[Any] = [username]
    if family_id is not None:
        query += " AND family_id = ?"
        params.append(family_id)
    query += " ORDER BY priority ASC, created_at DESC, id ASC"

    rows = conn.execute(query, params).fetchall()
    conn.close()

    due: List[Dict[str, Any]] = []
    for row in rows:
        reminder = dict(row)
        target_minutes = _parse_time_trigger_minutes(reminder.get("trigger_value"))
        if target_minutes is None:
            continue
        if target_minutes <= current_minutes:
            due.append(reminder)
    return due


def find_similar_active_reminders(item: str, family_id: Optional[int],
                                  trigger_value: Optional[str] = None,
                                  exclude_assignee: Optional[str] = None) -> List[Dict[str, Any]]:
    if family_id is None:
        return []
    conn = get_connection()
    query = """
        SELECT *
        FROM reminders
        WHERE family_id = ?
          AND done_at IS NULL
          AND LOWER(item) = LOWER(?)
          AND (expires_at IS NULL OR datetime(expires_at) >= datetime('now'))
    """
    params: List[Any] = [family_id, item]
    if trigger_value:
        query += " AND LOWER(COALESCE(trigger_value, '')) = LOWER(?)"
        params.append(trigger_value)
    if exclude_assignee:
        query += " AND COALESCE(assigned_to_username, '') != COALESCE(?, '')"
        params.append(exclude_assignee)
    query += " ORDER BY created_at DESC, id ASC"
    rows = conn.execute(query, params).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def update_reminder_lifecycle(reminder_ids: List[int], scope: str, expires_at: Optional[str] = None,
                              username: Optional[str] = None, family_id: Optional[int] = None) -> None:
    if scope not in {"unspecified", "once", "recurring", "until_date"}:
        raise ValueError(f"Unsupported reminder scope: {scope}")
    if not reminder_ids:
        return

    conn = get_connection()
    placeholders = ", ".join("?" for _ in reminder_ids)
    query = f"UPDATE reminders SET scope = ?, expires_at = ? WHERE id IN ({placeholders})"
    params: List[Any] = [scope, expires_at, *reminder_ids]
    if family_id is not None:
        query += " AND family_id = ?"
        params.append(family_id)
    elif username is not None:
        query += " AND username = ?"
        params.append(username)
    conn.execute(query, params)
    conn.commit()
    conn.close()


def mark_reminders_done(reminder_ids: List[int], username: Optional[str] = None,
                        family_id: Optional[int] = None) -> None:
    if not reminder_ids:
        return

    conn = get_connection()
    placeholders = ", ".join("?" for _ in reminder_ids)
    query = f"UPDATE reminders SET done_at = CURRENT_TIMESTAMP WHERE id IN ({placeholders})"
    params: List[Any] = list(reminder_ids)
    if family_id is not None:
        query += " AND family_id = ?"
        params.append(family_id)
    elif username is not None:
        query += " AND username = ?"
        params.append(username)
    conn.execute(query, params)
    conn.commit()
    conn.close()


def touch_reminders_triggered(reminder_ids: List[int], username: Optional[str] = None,
                              family_id: Optional[int] = None) -> None:
    if not reminder_ids:
        return

    conn = get_connection()
    placeholders = ", ".join("?" for _ in reminder_ids)
    query = f"UPDATE reminders SET last_triggered_at = CURRENT_TIMESTAMP WHERE id IN ({placeholders})"
    params: List[Any] = list(reminder_ids)
    if family_id is not None:
        query += " AND family_id = ?"
        params.append(family_id)
    elif username is not None:
        query += " AND username = ?"
        params.append(username)
    conn.execute(query, params)
    conn.commit()
    conn.close()


def update_memory(object_name: str, new_location_chain: List[str], raw_utterance: str,
                  username: Optional[str] = None, family_id: Optional[int] = None) -> Dict[str, Any]:
    conn = get_connection()
    cursor = conn.cursor()

    new_place_id = parse_location_chain(new_location_chain)
    identity = parse_object_identity(object_name)

    query = """
        SELECT id, place_id FROM location_memories
        WHERE LOWER(COALESCE(object_type, object_name)) = LOWER(?)
          AND COALESCE(owner, '') = COALESCE(?, '')
          AND is_active = 1
    """
    params: List[Any] = [identity["object_type"], identity["owner"]]
    query = _append_memory_scope_filter(query, params, username, family_id)
    cursor.execute(query, params)
    existing = cursor.fetchone()

    if not existing:
        conn.close()
        return {"error": "Object not found"}

    cursor.execute(
        "INSERT INTO memory_history (memory_id, action, old_place_id) VALUES (?, 'updated', ?)",
        (existing["id"], existing["place_id"])
    )
    cursor.execute(
        """UPDATE location_memories
           SET place_id = ?, last_confirmed_at = CURRENT_TIMESTAMP, raw_utterance = ?
           WHERE id = ?""",
        (new_place_id, raw_utterance, existing["id"])
    )

    conn.commit()
    conn.close()

    return {"memory_id": existing["id"], "new_place_id": new_place_id}


def deactivate_memory(object_name: str, raw_utterance: Optional[str] = None,
                      username: Optional[str] = None, family_id: Optional[int] = None) -> bool:
    conn = get_connection()
    cursor = conn.cursor()
    identity = parse_object_identity(object_name)

    query = """
        SELECT id FROM location_memories
        WHERE LOWER(COALESCE(object_type, object_name)) = LOWER(?)
          AND COALESCE(owner, '') = COALESCE(?, '')
          AND is_active = 1
    """
    params: List[Any] = [identity["object_type"], identity["owner"]]
    query = _append_memory_scope_filter(query, params, username, family_id)
    cursor.execute(query, params)
    existing = cursor.fetchone()

    if not existing:
        conn.close()
        return False

    cursor.execute(
        "INSERT INTO memory_history (memory_id, action) VALUES (?, 'deleted')",
        (existing["id"],)
    )
    cursor.execute(
        "UPDATE location_memories SET is_active = 0, raw_utterance = ? WHERE id = ?",
        (raw_utterance, existing["id"])
    )

    conn.commit()
    conn.close()
    return True


def _prune_place_chain(place_id: Optional[int], conn: sqlite3.Connection) -> None:
    current_id = place_id

    while current_id is not None:
        row = conn.execute(
            "SELECT id, parent_id FROM places WHERE id = ?",
            (current_id,)
        ).fetchone()

        if row is None:
            break

        has_child_place = conn.execute(
            "SELECT 1 FROM places WHERE parent_id = ? LIMIT 1",
            (current_id,)
        ).fetchone()
        has_memory = conn.execute(
            "SELECT 1 FROM location_memories WHERE place_id = ? LIMIT 1",
            (current_id,)
        ).fetchone()

        if has_child_place or has_memory:
            break

        parent_id = row["parent_id"]
        conn.execute(
            "DELETE FROM places WHERE id = ?",
            (current_id,)
        )
        current_id = parent_id


def delete_memory_by_id(memory_id: int, username: Optional[str] = None,
                        family_id: Optional[int] = None) -> bool:
    conn = get_connection()
    cursor = conn.cursor()

    query = "SELECT id, place_id FROM location_memories WHERE id = ?"
    params: List[Any] = [memory_id]
    if username is not None:
        if family_id is None:
            query += " AND username = ?"
            params.append(username)
        else:
            query += " AND (username = ? OR (family_id = ? AND visibility = 'shared'))"
            params.extend([username, family_id])
    cursor.execute(query, params)
    existing = cursor.fetchone()

    if not existing:
        conn.close()
        return False

    cursor.execute(
        "DELETE FROM memory_history WHERE memory_id = ?",
        (memory_id,)
    )
    cursor.execute(
        "DELETE FROM location_memories WHERE id = ?",
        (memory_id,)
    )
    _prune_place_chain(existing["place_id"], conn)

    conn.commit()
    conn.close()
    return True


def delete_reminder_by_id(reminder_id: int, username: Optional[str] = None,
                          family_id: Optional[int] = None) -> bool:
    conn = get_connection()
    cursor = conn.cursor()

    query = "SELECT id FROM reminders WHERE id = ?"
    params: List[Any] = [reminder_id]
    if username is not None:
        if family_id is None:
            query += " AND username = ?"
            params.append(username)
        else:
            query += " AND family_id = ?"
            params.append(family_id)
    cursor.execute(query, params)
    existing = cursor.fetchone()

    if not existing:
        conn.close()
        return False

    cursor.execute(
        "DELETE FROM reminders WHERE id = ?",
        (reminder_id,)
    )

    conn.commit()
    conn.close()
    return True


def _load_place_chain(place_id: Optional[int], conn: sqlite3.Connection) -> List[str]:
    chain: List[str] = []
    current_id = place_id

    while current_id is not None:
        row = conn.execute(
            "SELECT id, name, parent_id FROM places WHERE id = ?",
            (current_id,)
        ).fetchone()

        if row is None:
            break

        chain.append(row["name"])
        current_id = row["parent_id"]

    return chain


def get_memories(limit: int = 50, include_inactive: bool = False,
                 username: Optional[str] = None, family_id: Optional[int] = None) -> List[Dict[str, Any]]:
    conn = get_connection()
    cursor = conn.cursor()

    query = """
        SELECT id, username, family_id, visibility, object_name, owner, object_type, object_aliases, place_id, context_note, confidence,
               stored_at, last_confirmed_at, is_active, raw_utterance
        FROM location_memories
    """
    params: List[Any] = []

    clauses = []
    if not include_inactive:
        clauses.append("is_active = 1")
    if username is not None:
        if family_id is None:
            clauses.append("username = ?")
            params.append(username)
        else:
            clauses.append("(username = ? OR (family_id = ? AND visibility = 'shared'))")
            params.extend([username, family_id])

    if clauses:
        query += " WHERE " + " AND ".join(clauses)

    query += " ORDER BY last_confirmed_at DESC, stored_at DESC LIMIT ?"
    params.append(limit)

    cursor.execute(query, params)

    results = []
    for row in cursor.fetchall():
        location_chain = _load_place_chain(row["place_id"], conn)
        results.append({
            "id": row["id"],
            "username": row["username"],
            "family_id": row["family_id"],
            "visibility": row["visibility"],
            "object_name": row["object_name"],
            "owner": row["owner"],
            "object_type": row["object_type"],
            "object_aliases": json.loads(row["object_aliases"]),
            "location_chain": location_chain,
            "location_path": " > ".join(location_chain),
            "context_note": row["context_note"],
            "confidence": row["confidence"],
            "stored_at": row["stored_at"],
            "last_confirmed_at": row["last_confirmed_at"],
            "is_active": row["is_active"],
            "raw_utterance": row["raw_utterance"],
        })

    conn.close()
    return results


def get_recent_history(limit: int = 20, username: Optional[str] = None,
                       family_id: Optional[int] = None) -> List[Dict[str, Any]]:
    conn = get_connection()
    cursor = conn.cursor()

    query = """
        SELECT mh.id, mh.memory_id, mh.action, mh.old_place_id, mh.timestamp,
               lm.username, lm.family_id, lm.visibility, lm.object_name, lm.place_id AS current_place_id, lm.is_active
        FROM memory_history mh
        LEFT JOIN location_memories lm ON lm.id = mh.memory_id
    """
    params: List[Any] = []
    if username is not None:
        if family_id is None:
            query += " WHERE lm.username = ?"
            params.append(username)
        else:
            query += " WHERE (lm.username = ? OR (lm.family_id = ? AND lm.visibility = 'shared'))"
            params.extend([username, family_id])
    query += """
        ORDER BY mh.timestamp DESC, mh.id DESC
        LIMIT ?
    """
    params.append(limit)
    cursor.execute(query, params)

    results = []
    for row in cursor.fetchall():
        old_chain = _load_place_chain(row["old_place_id"], conn)
        current_chain = _load_place_chain(row["current_place_id"], conn)
        results.append({
            "id": row["id"],
            "memory_id": row["memory_id"],
            "username": row["username"],
            "family_id": row["family_id"],
            "visibility": row["visibility"],
            "object_name": row["object_name"],
            "action": row["action"],
            "old_location_chain": old_chain,
            "old_location_path": " > ".join(old_chain),
            "current_location_chain": current_chain,
            "current_location_path": " > ".join(current_chain),
            "is_active": row["is_active"],
            "timestamp": row["timestamp"],
        })

    conn.close()
    return results


def get_dashboard_snapshot(username: Optional[str] = None, family_id: Optional[int] = None) -> Dict[str, Any]:
    memories = get_memories(username=username, family_id=family_id)
    reminders = get_reminders(username=username, family_id=family_id)
    history = get_recent_history(username=username, family_id=family_id)
    members = get_family_members(family_id)

    return {
        "memories": memories,
        "reminders": reminders,
        "history": history,
        "family_members": members,
        "counts": {
            "memories": len(memories),
            "reminders": len(reminders),
            "history": len(history),
            "family_members": len(members),
        },
    }


SEMANTIC_SYNONYMS = {
    "document": {"document", "documents", "paper", "papers", "file", "files", "certificate", "certificates", "marksheet", "markscard", "passport", "migration"},
    "medicine": {"medicine", "medication", "tablet", "tablets", "pill", "pills"},
    "office": {"office", "work"},
    "gym": {"gym", "workout"},
    "home": {"home", "house"},
    "carry": {"carry", "take", "bring"},
    "buy": {"buy", "get", "purchase", "pickup", "pick"},
    "drawer": {"drawer", "drawers"},
    "almirah": {"almirah", "wardrobe", "cabinet", "cupboard"},
    "key": {"key", "keys"},
}


SEMANTIC_STOPWORDS = {
    "a", "an", "and", "are", "at", "by", "do", "for", "from", "have", "i", "in", "is",
    "kept", "me", "my", "of", "on", "or", "should", "show", "the", "things", "to", "what",
    "where", "which", "with", "you",
}


def _semantic_tokens(value: Optional[str]) -> List[str]:
    if not isinstance(value, str):
        return []
    normalized = value.lower().replace("livingroom", "living room").replace("pick-up", "pickup")
    raw_tokens = re.findall(r"[a-z0-9']+", normalized)
    tokens: List[str] = []
    for token in raw_tokens:
        token = token.strip("'")
        if not token or token in SEMANTIC_STOPWORDS:
            continue
        if len(token) > 3 and token.endswith("s"):
            token = token[:-1]
        tokens.append(token)
    return tokens


def _expand_semantic_tokens(tokens: List[str]) -> set:
    expanded = set(tokens)
    for token in list(tokens):
        for values in SEMANTIC_SYNONYMS.values():
            normalized_values = {_semantic_tokens(value)[0] for value in values if _semantic_tokens(value)}
            if token in normalized_values:
                expanded.update(normalized_values)
    return expanded


def _semantic_score(query_tokens: set, weighted_text: List[tuple]) -> float:
    score = 0.0
    for text, weight in weighted_text:
        tokens = set(_semantic_tokens(text))
        if not tokens:
            continue
        overlap = query_tokens & tokens
        score += len(overlap) * weight
        for query_token in query_tokens:
            if any(query_token in token or token in query_token for token in tokens if len(token) >= 3):
                score += 0.35 * weight
    return score


def semantic_search(query: str, username: Optional[str] = None,
                    family_id: Optional[int] = None, limit: int = 10) -> List[Dict[str, Any]]:
    query_tokens = _expand_semantic_tokens(_semantic_tokens(query))
    if not query_tokens:
        return []

    results: List[Dict[str, Any]] = []

    for memory in get_memories(limit=200, username=username, family_id=family_id):
        location_path = memory.get("location_path", "")
        aliases = " ".join(memory.get("object_aliases") or [])
        score = _semantic_score(
            query_tokens,
            [
                (memory.get("object_name"), 3.0),
                (memory.get("object_type"), 2.0),
                (memory.get("owner"), 1.2),
                (aliases, 1.5),
                (location_path, 2.2),
                (memory.get("context_note"), 1.0),
                (memory.get("raw_utterance"), 0.8),
            ],
        )
        if score > 0:
            results.append({
                "type": "memory",
                "score": round(score, 3),
                "title": memory.get("object_name"),
                "subtitle": location_path,
                "record": memory,
            })

    for reminder in get_reminders(username=username, family_id=family_id):
        score = _semantic_score(
            query_tokens,
            [
                (reminder.get("item"), 3.0),
                (reminder.get("reason"), 1.2),
                (reminder.get("trigger_value"), 2.2),
                (reminder.get("category"), 0.8),
                (reminder.get("assigned_to_username"), 0.8),
                (reminder.get("username"), 0.5),
            ],
        )
        if score > 0:
            results.append({
                "type": "reminder",
                "score": round(score, 3),
                "title": reminder.get("item"),
                "subtitle": reminder.get("trigger_value"),
                "record": reminder,
            })

    results.sort(key=lambda item: (-item["score"], item["type"], str(item.get("title") or "")))
    return results[:limit]
