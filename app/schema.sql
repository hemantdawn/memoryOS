-- Places table: location hierarchy
CREATE TABLE IF NOT EXISTS places (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    type        TEXT NOT NULL CHECK(type IN ('home','room','furniture','container','zone')),
    parent_id   INTEGER REFERENCES places(id),
    aliases     TEXT DEFAULT '[]',
    created_at  DATETIME DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(name, parent_id)
);

-- Users and family workspaces
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    display_name  TEXT NOT NULL,
    created_at    DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS families (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    name                TEXT NOT NULL,
    created_by_username TEXT NOT NULL,
    created_at          DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS family_members (
    family_id INTEGER NOT NULL REFERENCES families(id),
    username  TEXT NOT NULL REFERENCES users(username),
    role      TEXT NOT NULL DEFAULT 'member' CHECK(role IN ('admin','member')),
    joined_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (family_id, username)
);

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
);

CREATE TABLE IF NOT EXISTS pending_actions (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    username   TEXT NOT NULL,
    type       TEXT NOT NULL,
    payload    TEXT NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    expires_at DATETIME,
    UNIQUE(username, type)
);

-- Location memories: where things are stored
CREATE TABLE IF NOT EXISTS location_memories (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    username          TEXT,
    family_id         INTEGER REFERENCES families(id),
    visibility        TEXT DEFAULT 'private' CHECK(visibility IN ('private','shared')),
    object_name       TEXT NOT NULL,
    owner             TEXT,
    object_type       TEXT,
    object_aliases    TEXT DEFAULT '[]',
    place_id          INTEGER REFERENCES places(id),
    context_note      TEXT,
    confidence        REAL DEFAULT 1.0,
    stored_at         DATETIME DEFAULT CURRENT_TIMESTAMP,
    last_confirmed_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    is_active         BOOLEAN DEFAULT 1,
    raw_utterance     TEXT
);

-- FTS5 virtual table for fuzzy object search
CREATE VIRTUAL TABLE IF NOT EXISTS location_memories_fts USING fts5(
    object_name,
    object_aliases,
    context_note,
    content='location_memories',
    content_rowid='id'
);

-- Reminders: things to remember / buy
CREATE TABLE IF NOT EXISTS reminders (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT,
    family_id     INTEGER REFERENCES families(id),
    assigned_to_username TEXT,
    item          TEXT NOT NULL,
    reason        TEXT,
    trigger_type  TEXT CHECK(trigger_type IN ('time','event','manual')),
    trigger_value TEXT,
    category      TEXT DEFAULT 'other',
    priority      INTEGER DEFAULT 2,
    scope         TEXT DEFAULT 'unspecified' CHECK(scope IN ('unspecified','once','recurring','until_date')),
    expires_at    DATETIME,
    last_triggered_at DATETIME,
    created_at    DATETIME DEFAULT CURRENT_TIMESTAMP,
    done_at       DATETIME
);

-- Memory history: audit trail
CREATE TABLE IF NOT EXISTS memory_history (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    memory_id    INTEGER,
    action       TEXT CHECK(action IN ('created','updated','confirmed','deleted')),
    old_place_id INTEGER,
    timestamp    DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- Triggers to keep FTS5 in sync
CREATE TRIGGER IF NOT EXISTS location_memories_ai AFTER INSERT ON location_memories BEGIN
    INSERT INTO location_memories_fts(rowid, object_name, object_aliases, context_note)
    VALUES (new.id, new.object_name, new.object_aliases, new.context_note);
END;

CREATE TRIGGER IF NOT EXISTS location_memories_ad AFTER DELETE ON location_memories BEGIN
    INSERT INTO location_memories_fts(location_memories_fts, rowid, object_name, object_aliases, context_note)
    VALUES ('delete', old.id, old.object_name, old.object_aliases, old.context_note);
END;

CREATE TRIGGER IF NOT EXISTS location_memories_au AFTER UPDATE ON location_memories BEGIN
    INSERT INTO location_memories_fts(location_memories_fts, rowid, object_name, object_aliases, context_note)
    VALUES ('delete', old.id, old.object_name, old.object_aliases, old.context_note);
    INSERT INTO location_memories_fts(rowid, object_name, object_aliases, context_note)
    VALUES (new.id, new.object_name, new.object_aliases, new.context_note);
END;
