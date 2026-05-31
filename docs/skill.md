---
name: memoryos-ai
description: Build and extend memoryOS AI — a local-first, voice+text personal memory system that stores where physical objects are kept and condition-based reminders. Use this skill whenever the user asks to: add a new feature to memoryOS AI, write any module (agent/nlu.py, app/database.py, app/handlers.py, app/responder.py, app/main.py), debug the NLU extraction pipeline, improve the Ollama/LLM prompt, write the SQLite schema or queries, add a new intent handler, build the test harness, or work on anything related to the memoryOS AI project. Also use when the user mentions "memory system", "object location tracker", "where did I keep", or "personal reminder pipeline".
---

# memoryOS AI — Claude Code Skill

A local-first personal memory system. Users store where physical objects are kept and log condition-based reminders via text (later voice). Everything runs on-device: Ollama for NLU, SQLite for storage, FastAPI for the HTTP layer.

---

## Project overview

**Core capability 1 — Location memory**
User says: "I kept my passport in the grey drawer under the TV"
System stores: object=passport, location_chain=[grey drawer, living room], context=under the TV

**Core capability 2 — Condition reminders**
User says: "Coffee powder is almost over, remind me to buy it"
System stores: item=coffee powder, reason=running low, trigger=next grocery trip

**Core capability 3 — Query recall**
User asks: "Where is my passport?" → direct answer with staleness check
User asks: "What do I need to buy?" → aggregated reminder list

---

## Project structure

```
memoryos-ai/
├── app/
│   ├── main.py          # FastAPI app and API routes
│   ├── database.py      # SQLite setup, FTS5, and queries
│   ├── handlers.py      # Intent handlers
│   ├── responder.py     # Natural language response formatter
│   ├── schema.sql       # DB DDL
│   └── config.py        # Model, DB path, auth, thresholds
├── agent/
│   ├── nlu.py           # Regex-first NLU + Ollama fallback
│   ├── prompts.py       # LLM extraction prompts
│   ├── tools.py         # Agent tool registry
│   ├── router.py        # Tool routing
│   └── workflow.py      # Multi-step tool execution
├── memory/
├── tasks/
├── rag/
├── frontend/
├── static/
├── data/
├── docs/
└── tests/
```

---

## Data model

### places table — location hierarchy
```sql
CREATE TABLE places (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    type        TEXT NOT NULL CHECK(type IN ('home','room','furniture','container','zone')),
    parent_id   INTEGER REFERENCES places(id),
    aliases     TEXT DEFAULT '[]',   -- JSON array of alternate names
    created_at  DATETIME DEFAULT CURRENT_TIMESTAMP
);
```

### location_memories table — where things are
```sql
CREATE TABLE location_memories (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    object_name       TEXT NOT NULL,
    object_aliases    TEXT DEFAULT '[]',   -- JSON array
    place_id          INTEGER REFERENCES places(id),
    context_note      TEXT,
    confidence        REAL DEFAULT 1.0,
    stored_at         DATETIME DEFAULT CURRENT_TIMESTAMP,
    last_confirmed_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    is_active         BOOLEAN DEFAULT 1,
    raw_utterance     TEXT
);

-- FTS5 virtual table for fuzzy object search
CREATE VIRTUAL TABLE location_memories_fts USING fts5(
    object_name,
    object_aliases,
    context_note,
    content='location_memories',
    content_rowid='id'
);
```

### reminders table — things to remember / buy
```sql
CREATE TABLE reminders (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    item          TEXT NOT NULL,
    reason        TEXT,
    trigger_type  TEXT CHECK(trigger_type IN ('time','event','manual')),
    trigger_value TEXT,
    category      TEXT DEFAULT 'other',
    priority      INTEGER DEFAULT 2,
    created_at    DATETIME DEFAULT CURRENT_TIMESTAMP,
    done_at       DATETIME
);
```

### memory_history table — audit trail
```sql
CREATE TABLE memory_history (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    memory_id    INTEGER,
    action       TEXT CHECK(action IN ('created','updated','confirmed','deleted')),
    old_place_id INTEGER,
    timestamp    DATETIME DEFAULT CURRENT_TIMESTAMP
);
```

---

## Intent types

| Intent | Trigger phrase examples |
|---|---|
| STORE_LOCATION | "I kept X in Y", "I put X on/in Y", "X is in Y" |
| QUERY_LOCATION | "Where is X?", "Where did I keep X?", "Find my X" |
| STORE_REMINDER | "Remind me to buy X", "X is running low", "Don't forget X" |
| QUERY_REMINDER | "What do I need to buy?", "What are my reminders?" |
| UPDATE | "I moved X to Y", "X is now in Y" |
| DELETE | "Remove X", "I threw away X", "Forget X" |
| UNKNOWN | Anything that doesn't fit — ask for clarification |

---

## NLU extraction (agent/prompts.py)

The system prompt for Ollama. Return ONLY valid JSON, no prose.

```python
SYSTEM_PROMPT = """
You are a memory extraction assistant. Extract structured data from the user's message.
Return ONLY valid JSON. No explanation, no markdown, no preamble.

Output schema:
{
  "intent": "STORE_LOCATION|STORE_REMINDER|QUERY_LOCATION|QUERY_REMINDER|UPDATE|DELETE|UNKNOWN",
  "object": "string or null",
  "location_chain": ["innermost container", "furniture/zone", "room"],
  "context_note": "string or null",
  "trigger": {"type": "time|event|manual|null", "value": "string or null"},
  "confidence": 0.0 to 1.0
}

Rules:
- location_chain goes from innermost to outermost. E.g. ["blue bag", "top shelf", "bedroom cupboard", "bedroom"]
- If querying, location_chain is []
- confidence reflects how clearly the intent is expressed
- For UNKNOWN, set all other fields to null

Examples:

User: "I kept my passport in the grey drawer under the TV"
{"intent":"STORE_LOCATION","object":"passport","location_chain":["grey drawer","living room"],"context_note":"under the TV","trigger":{"type":null,"value":null},"confidence":0.95}

User: "Where is my degree certificate?"
{"intent":"QUERY_LOCATION","object":"degree certificate","location_chain":[],"context_note":null,"trigger":{"type":null,"value":null},"confidence":0.98}

User: "Coffee powder is almost over, remind me to buy it"
{"intent":"STORE_REMINDER","object":"coffee powder","location_chain":[],"context_note":"running low","trigger":{"type":"event","value":"next grocery trip"},"confidence":0.92}

User: "What do I need to buy?"
{"intent":"QUERY_REMINDER","object":null,"location_chain":[],"context_note":null,"trigger":{"type":null,"value":null},"confidence":0.99}

User: "I moved my charger to the study table"
{"intent":"UPDATE","object":"charger","location_chain":["study table","study"],"context_note":null,"trigger":{"type":null,"value":null},"confidence":0.96}
"""
```

---

## Request pipeline

```
POST /chat { "text": "..." }
     ↓
agent/nlu.py  →  Ollama (Qwen2.5 0.5B or Llama3.2 3B)
           returns { intent, object, location_chain, context_note, trigger, confidence }
     ↓
app/handlers.py  →  routes by intent
  STORE_LOCATION  →  db.upsert_memory()
  QUERY_LOCATION  →  db.search_object()   ← FTS5
  STORE_REMINDER  →  db.insert_reminder()
  QUERY_REMINDER  →  db.get_reminders()
  UPDATE          →  db.update_memory()
  DELETE          →  db.deactivate_memory()
     ↓
app/responder.py  →  natural language answer
               + staleness warning if last_confirmed_at > STALE_DAYS
     ↓
{ "reply": "..." }
```

---

## Config (app/config.py)

```python
OLLAMA_MODEL    = "qwen2.5:0.5b"       # swap to llama3.2:3b for better accuracy
OLLAMA_BASE_URL = "http://localhost:11434"
DB_PATH         = "data/memoryos.db"
STALE_DAYS      = 30                    # warn if memory older than this
MIN_CONFIDENCE  = 0.7                   # ask clarification below this threshold
```

---

## Key implementation rules

**NLU call** — always set `format="json"` in the Ollama request and validate the returned JSON schema before passing to the router. If JSON is malformed, retry once with a stricter prompt before returning an error.

**FTS5 search** — search both `object_name` and `object_aliases`. Rank by BM25 then by `last_confirmed_at` descending. Return top 3 candidates; if more than 1 has confidence > 0.8, ask the user to disambiguate.

**Place upsert** — before inserting a new place, check if a place with the same name (case-insensitive) already exists under the same parent. Reuse it rather than creating a duplicate.

**Staleness check** — in app/responder.py, always compute `days_since = (now - last_confirmed_at).days`. If `days_since > STALE_DAYS`, append: `"(Note: this was stored {days_since} days ago — confirm it's still there)"`.

**Confidence gate** — if `confidence < MIN_CONFIDENCE` from NLU, do not write to DB. Instead return a clarifying question asking the user to rephrase.

**Raw utterance** — always store the original text in `raw_utterance` on location_memories. This is your training data for future fine-tuning.

**History log** — every UPDATE and DELETE must write a row to `memory_history` before modifying the main record.

---

## Ollama setup (run once)

```bash
# Install Ollama
curl -fsSL https://ollama.com/install.sh | sh

# Pull the model (start small, upgrade if accuracy is poor)
ollama pull qwen2.5:0.5b

# Verify it's running
ollama run qwen2.5:0.5b "Say hello in JSON: {\"message\": \"...\"}"
```

---

## Test harness (tests/test_utterances.py)

When building or modifying agent/nlu.py, always run against this set to check for regressions:

```python
TEST_CASES = [
    # STORE_LOCATION
    ("I kept my passport in the grey drawer under the TV", "STORE_LOCATION"),
    ("My degree is in the blue bag on the top shelf of the bedroom cupboard", "STORE_LOCATION"),
    ("Put the charger on the study table", "STORE_LOCATION"),
    ("Keys are hanging on the hook near the main door", "STORE_LOCATION"),

    # QUERY_LOCATION
    ("Where is my passport?", "QUERY_LOCATION"),
    ("Where did I keep my degree certificate?", "QUERY_LOCATION"),
    ("Find my charger", "QUERY_LOCATION"),
    ("Which shelf has my books?", "QUERY_LOCATION"),

    # STORE_REMINDER
    ("Coffee powder is almost over, remind me to buy it", "STORE_REMINDER"),
    ("Need to get vegetables when I go to the market", "STORE_REMINDER"),
    ("Milk is finishing, add it to my list", "STORE_REMINDER"),

    # QUERY_REMINDER
    ("What do I need to buy?", "QUERY_REMINDER"),
    ("Show me my reminders", "QUERY_REMINDER"),
    ("What's on my grocery list?", "QUERY_REMINDER"),

    # UPDATE
    ("I moved my charger to the living room", "UPDATE"),
    ("The passport is now in the locker, not the drawer", "UPDATE"),

    # DELETE
    ("I threw away the old charger", "DELETE"),
    ("Remove passport from my list, I know where it is", "DELETE"),
]
```

---

## Phase roadmap

**Phase 1 (text, current)** — app/schema.sql → app/database.py → agent/prompts.py + agent/nlu.py → app/handlers.py → app/main.py → test harness

**Phase 2 (voice)** — add Whisper.cpp STT endpoint, pipe audio → transcript → existing /chat pipeline unchanged

**Phase 3 (fine-tune)** — collect `raw_utterance` logs from real use → build training set → LoRA fine-tune Qwen2.5 0.5B → export GGUF → replace Ollama model

**Phase 4 (mobile)** — React Native wrapper, llama.cpp on-device, SQLite via Expo SQLite

---

## Common tasks for Claude Code

- "Write app/database.py" → implement all functions listed in the pipeline section, include FTS5 triggers
- "Write agent/nlu.py" → Ollama call with JSON validation and one retry on malformed output  
- "Write app/handlers.py" → one function per intent, call db functions, return structured result
- "Write app/responder.py" → template-based formatter, staleness check, disambiguation prompt
- "Add a new intent" → update SYSTEM_PROMPT examples, add handler function, add router case
- "Run the test harness" → execute tests/test_utterances.py, report pass/fail per intent
- "Improve NLU accuracy" → add more few-shot examples to SYSTEM_PROMPT, re-run test harness
- "Log training data" → ensure raw_utterance is saved, add export function to dump as JSONL
