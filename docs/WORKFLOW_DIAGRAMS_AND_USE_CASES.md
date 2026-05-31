# memoryOS AI Workflow Diagrams and Use Cases

## Purpose

This document explains the complete workflow of the memoryOS AI project with diagrams, example flows, positive cases, and negative cases for each supported use case.

memoryOS AI is a local-first memory assistant. It stores:

- where physical objects are kept
- event-based or manual reminders
- location update history

The application uses:

- FastAPI for the `/chat` API
- rule-first NLU in `agent/nlu.py`
- Ollama/LLM fallback using prompts from `agent/prompts.py`
- SQLite storage through `app/database.py`
- SQLite FTS5 for fuzzy object search
- response formatting through `app/responder.py`

## 1. Complete System Workflow

```mermaid
flowchart TD
    A[User enters text in UI or API] --> B[POST /chat in app/main.py]
    B --> C[Normalize mode]
    C --> D{Mode is auto?}

    D -- Yes --> E[No forced intent]
    D -- No --> F[Map mode to forced intent]

    E --> G[agent.nlu.extract_intent]
    F --> G

    G --> H{Forced intent exists?}
    H -- Yes --> I[Try extract_with_mode]
    H -- No --> J[Try extract_with_rules]

    I --> K{Mode rule matched?}
    K -- Yes --> L[Return extracted JSON]
    K -- No --> J

    J --> M{Rule matched?}
    M -- Yes --> L
    M -- No --> N[Call Ollama with SYSTEM_PROMPT]

    N --> O{Valid JSON?}
    O -- No --> P[Retry with RETRY_PROMPT]
    O -- Yes --> Q[normalize_extraction]
    P --> Q

    Q --> R{Schema valid?}
    R -- No --> S[Return extraction error]
    R -- Yes --> L

    L --> T{Auto mode confidence below MIN_CONFIDENCE?}
    T -- Yes --> U[Ask user to rephrase]
    T -- No --> V{Forced mode missing required fields?}

    V -- Yes --> W[Return mode-specific missing field message]
    V -- No --> X[Route by intent]

    X --> X1[STORE_LOCATION handler]
    X --> X2[QUERY_LOCATION handler]
    X --> X3[STORE_REMINDER handler]
    X --> X4[QUERY_REMINDER handler]
    X --> X5[UPDATE handler]
    X --> X6[DELETE handler]
    X --> X7[UNKNOWN handler]

    X1 --> Y[app/database.py]
    X2 --> Y
    X3 --> Y
    X4 --> Y
    X5 --> Y
    X6 --> Y
    X7 --> Z[app/responder.py]

    Y --> Z[app/responder.py]
    Z --> AA[ChatResponse reply, intent, mode]
```

## 2. Request Lifecycle

```mermaid
sequenceDiagram
    participant User
    participant API as app/main.py /chat
    participant NLU as agent/nlu.py
    participant LLM as Ollama
    participant Handler as app/handlers.py
    participant DB as app/database.py / SQLite
    participant Resp as app/responder.py

    User->>API: text + mode
    API->>API: normalize_mode
    API->>NLU: extract_intent(text, forced_intent)
    NLU->>NLU: try forced rules if mode is not auto
    NLU->>NLU: try rule-based extraction
    alt no rule match
        NLU->>LLM: prompt for JSON extraction
        LLM-->>NLU: JSON content
        NLU->>NLU: normalize and validate schema
    end
    NLU-->>API: extracted intent JSON
    API->>API: confidence and missing field checks
    API->>Handler: route by intent
    Handler->>DB: insert, update, search, or delete
    DB-->>Handler: result
    Handler-->>API: handler_result
    API->>Resp: generate_response
    Resp-->>API: reply text
    API-->>User: ChatResponse
```

## 3. Data Model Diagram

```mermaid
erDiagram
    PLACES ||--o{ PLACES : parent_child
    PLACES ||--o{ LOCATION_MEMORIES : contains
    LOCATION_MEMORIES ||--o{ MEMORY_HISTORY : has

    PLACES {
        integer id PK
        text name
        text type
        integer parent_id FK
        text aliases
        datetime created_at
    }

    LOCATION_MEMORIES {
        integer id PK
        text object_name
        text object_aliases
        integer place_id FK
        text context_note
        real confidence
        datetime stored_at
        datetime last_confirmed_at
        boolean is_active
        text raw_utterance
    }

    REMINDERS {
        integer id PK
        text item
        text reason
        text trigger_type
        text trigger_value
        text category
        integer priority
        datetime created_at
        datetime done_at
    }

    MEMORY_HISTORY {
        integer id PK
        integer memory_id
        text action
        integer old_place_id
        datetime timestamp
    }
```

Notes:

- `location_memories_fts` is an FTS5 virtual table linked to `location_memories`.
- SQLite triggers keep `location_memories_fts` in sync after insert, update, and delete.
- Reminders are independent from places because they are event/manual/time-based rather than location-chain-based.

## 4. NLU Workflow

```mermaid
flowchart TD
    A[Raw user text] --> B[Clean text]
    B --> C{Forced intent?}

    C -- Yes --> D[extract_with_mode]
    D --> E{Matched forced-mode pattern?}
    E -- Yes --> F[Build extraction]
    E -- No --> G[extract_with_rules]

    C -- No --> G

    G --> H{Matched known rule?}
    H -- Yes --> F
    H -- No --> I[Ollama SYSTEM_PROMPT]

    I --> J{JSON parse success?}
    J -- No --> K[Retry stricter prompt]
    J -- Yes --> L[normalize_extraction]
    K --> L

    L --> M[validate_schema]
    M --> N{Valid?}
    N -- Yes --> O[Return extraction]
    N -- No --> P[Return NLU error]
    F --> O
```

Why rule-first:

- common commands become deterministic
- tests can directly verify extraction
- fewer LLM calls
- better local/offline behavior

Why keep LLM fallback:

- handles natural language not covered by rules
- allows flexible phrasing
- improves UX when the user writes unexpected text

## 5. Intent Routing Diagram

```mermaid
flowchart TD
    A[Extracted intent] --> B{Intent}
    B -- STORE_LOCATION --> C[handle_store_location]
    B -- QUERY_LOCATION --> D[handle_query_location]
    B -- STORE_REMINDER --> E[handle_store_reminder]
    B -- QUERY_REMINDER --> F[handle_query_reminder]
    B -- UPDATE --> G[handle_update]
    B -- DELETE --> H[handle_delete]
    B -- UNKNOWN --> I[handle_unknown]

    C --> C1[db.upsert_memory]
    D --> D1[db.search_object]
    E --> E1[db.insert_reminder per item]
    F --> F1[db.get_reminders or get_reminders_filtered]
    G --> G1[db.update_memory]
    H --> H1[db.deactivate_memory]
    I --> I1[requires clarification]

    C1 --> J[generate_response]
    D1 --> J
    E1 --> J
    F1 --> J
    G1 --> J
    H1 --> J
    I1 --> J
```

## 6. Example Workflow: Multi-Item Office Reminder

Input:

```text
whenever i am leaving for office remind me to take helmet, bike keys.
```

### Step 1: API Receives Request

```json
{
  "text": "whenever i am leaving for office remind me to take helmet, bike keys.",
  "mode": "auto"
}
```

### Step 2: NLU Rule Match

The Auto rule for event reminders matches:

```python
r"^(?:before|when|whenever|while)\s+(?P<trigger>.+?)\s+remind\s+me\s+to\s+(?:take|bring|carry)\s+(?P<objects>.+?)[.!?]?$"
```

Captured values:

```text
trigger = i am leaving for office
objects = helmet, bike keys
```

### Step 3: Trigger Normalization

```text
i am leaving for office -> leaving for office
```

### Step 4: Item Splitting

```text
helmet, bike keys -> ["helmet", "bike keys"]
```

### Step 5: Structured Extraction

```json
{
  "intent": "STORE_REMINDER",
  "object": "helmet",
  "items": ["helmet", "bike keys"],
  "location_chain": [],
  "context_note": "carry before event",
  "trigger": {
    "type": "event",
    "value": "leaving for office"
  },
  "confidence": 0.97
}
```

### Step 6: Handler Stores Each Item

`handle_store_reminder` uses:

```python
items = extracted.get("items") or ([object_name] if object_name else [])
```

It inserts one row per item:

| item | reason | trigger_type | trigger_value |
|---|---|---|---|
| helmet | carry before event | event | leaving for office |
| bike keys | carry before event | event | leaving for office |

### Step 7: Response

```text
Added 2 reminders for leaving for office: helmet, bike keys.
```

## 7. Example Retrieval Workflow: Ask What To Carry

Input:

```text
i am leaving for office what are the things i should carry
```

### Flow

```mermaid
flowchart TD
    A[User asks what to carry] --> B[Rule detects QUERY_REMINDER]
    B --> C[Normalize trigger to leaving for office]
    C --> D[handle_query_reminder]
    D --> E[db.get_reminders_filtered]
    E --> F[Filter trigger_type event]
    F --> G[Filter trigger_value leaving for office]
    G --> H[Return matching reminder rows]
    H --> I[format_query_reminder_response]
    I --> J[Reply with bullet list]
```

Response:

```text
For leaving for office, remember to carry:
- helmet
- bike keys
```

## 8. Use Case Matrix

### 8.1 STORE_LOCATION

Purpose:

Store where an object is located.

Positive examples:

| User input | Expected extraction | Expected result |
|---|---|---|
| `I kept my passport in the grey drawer` | object=`passport`, location_chain=`["grey drawer"]` | Store new memory |
| `Put the charger on the study table` | object=`charger`, location_chain=`["study table"]` | Store charger location |
| `Keys are hanging on the hook near the main door` | object=`Keys`, location_chain=`["hook near the main door"]` | Store key location |

Workflow:

```mermaid
flowchart TD
    A[STORE_LOCATION extraction] --> B{Object present?}
    B -- No --> C[Error: No object specified]
    B -- Yes --> D{Location chain present?}
    D -- No in forced mode --> E[Missing field reply]
    D -- Yes --> F[parse_location_chain]
    F --> G[upsert_place chain]
    G --> H{Active memory for object exists?}
    H -- Yes --> I[Update memory and add history row]
    H -- No --> J[Insert memory and add created history row]
    I --> K[Responder: stored]
    J --> K
```

Negative cases:

| Case | Example | Current behavior |
|---|---|---|
| Missing object | `in the drawer` in Store Location mode | Missing item message |
| Missing location | `passport` in Store Location mode | Missing location message |
| Ambiguous natural language | `passport maybe drawer` | May fall to LLM or low confidence |
| Wrong mode | User selects Query mode but says store phrase | Forced mode may coerce differently |
| Existing active object | `passport in locker` after passport already stored | Updates existing memory instead of inserting duplicate |

Design notes:

- Existing memories are updated by object name.
- `raw_utterance` is stored for future debugging or improvement.
- `memory_history` records create/update events.

### 8.2 QUERY_LOCATION

Purpose:

Find where an object is stored.

Positive examples:

| User input | Expected extraction | Expected result |
|---|---|---|
| `Where is my passport?` | object=`passport` | Search FTS and return location |
| `Find my charger` | object=`charger` | Return charger location if found |
| `Which shelf has my books?` | object=`books` | Search object memory |

Workflow:

```mermaid
flowchart TD
    A[QUERY_LOCATION extraction] --> B{Object present?}
    B -- No --> C[Error: No object specified in query]
    B -- Yes --> D[db.search_object]
    D --> E[FTS5 MATCH query]
    E --> F{Any active results?}
    F -- No --> G[Responder: no record found]
    F -- Yes --> H[Load place chain]
    H --> I[Pick top result]
    I --> J{Stale memory?}
    J -- Yes --> K[Append staleness warning]
    J -- No --> L[Return location]
    K --> L
```

Negative cases:

| Case | Example | Current behavior |
|---|---|---|
| Object not stored | `Where is my umbrella?` | Says no record found |
| Query too vague | `Where is it?` | May ask clarification or fail object extraction |
| FTS lexical mismatch | `Where are my specs?` when stored as `glasses` | May fail unless aliases/FTS match |
| Multiple similar objects | `Where is charger?` with multiple charger-like records | Returns top result and notes multiple matches |
| Stale memory | Memory older than `STALE_DAYS` | Adds confirmation warning |

Design notes:

- FTS5 gives fuzzy lexical retrieval.
- Results are ordered by BM25 and `last_confirmed_at`.
- Current implementation returns top result, with a note if more than one match exists.

### 8.3 STORE_REMINDER

Purpose:

Store something the user needs to remember, buy, take, bring, or carry.

Positive examples:

| User input | Expected extraction | Expected result |
|---|---|---|
| `Coffee powder is almost over, remind me to buy it` | item=`coffee powder`, trigger=`next grocery trip` | Store grocery reminder |
| `whenever i am leaving for office remind me to take helmet, bike keys` | items=`["helmet", "bike keys"]`, trigger=`leaving for office` | Store two event reminders |
| `remind me to buy milk` | item=`milk` | Store manual reminder |

Workflow:

```mermaid
flowchart TD
    A[STORE_REMINDER extraction] --> B{Items present?}
    B -- No --> C[Error: No item specified for reminder]
    B -- Yes --> D[Normalize trigger if present]
    D --> E[Loop through items]
    E --> F[db.insert_reminder]
    F --> G{More items?}
    G -- Yes --> E
    G -- No --> H[Responder confirms item count]
```

Negative cases:

| Case | Example | Current behavior |
|---|---|---|
| Missing item | `remind me` | Missing item or clarification |
| Unsupported event phrasing | `every office time remind helmet` | May fall to LLM or fail |
| Duplicate reminder | Same reminder entered twice | Current code may store duplicates |
| LLM returns only `object` | Multi-item reminder through fallback | Handler stores only first item unless `items` exists |
| Trigger mismatch | Stored as `office leaving`, queried as `leaving for office` | May not retrieve unless normalized to same value |

Design notes:

- Multi-item reminders are stored as separate rows.
- `object` remains the first item for backward compatibility.
- `items` is the complete list.
- Trigger normalization is important for later retrieval.

### 8.4 QUERY_REMINDER

Purpose:

Retrieve pending reminders, either all reminders or reminders for a specific event.

Positive examples:

| User input | Expected extraction | Expected result |
|---|---|---|
| `Show me my reminders` | no trigger | Return all pending reminders |
| `What do I need to buy?` | no trigger | Return all pending reminders |
| `i am leaving for office what are the things i should carry` | trigger=`leaving for office` | Return matching event reminders |

Workflow:

```mermaid
flowchart TD
    A[QUERY_REMINDER extraction] --> B{Trigger present?}
    B -- Yes --> C[db.get_reminders_filtered]
    B -- No --> D[db.get_reminders]
    C --> E{Reminder rows found?}
    D --> E
    E -- No --> F[Responder: no pending reminders]
    E -- Yes --> G{Trigger query?}
    G -- Yes --> H[Return carry list]
    G -- No --> I[Return general reminder list]
```

Negative cases:

| Case | Example | Current behavior |
|---|---|---|
| No reminders exist | `Show me my reminders` | Says no pending reminders |
| Trigger has no matches | `leaving for gym what should I carry` | Says no reminders for that trigger |
| Trigger not normalized same way | Stored with one phrase, queried with another | May miss reminders |
| Completed reminders | `done_at` is set | Hidden by default |
| Vague event query | `what should I carry?` | May not extract trigger |

Design notes:

- General queries use `get_reminders`.
- Event queries use `get_reminders_filtered`.
- Filtering is exact case-insensitive match on normalized trigger value.

### 8.5 UPDATE

Purpose:

Update the location of an existing object memory.

Positive examples:

| User input | Expected extraction | Expected result |
|---|---|---|
| `I moved my charger to the living room` | object=`charger`, location=`living room` | Update charger location |
| `The passport is now in the locker` | object=`passport`, location=`locker` | Update passport location |

Workflow:

```mermaid
flowchart TD
    A[UPDATE extraction] --> B{Object present?}
    B -- No --> C[Error: No object specified]
    B -- Yes --> D{Location chain present?}
    D -- No --> E[Missing location message in forced mode]
    D -- Yes --> F[db.update_memory]
    F --> G{Existing active object found?}
    G -- No --> H[Error: Object not found]
    G -- Yes --> I[Insert memory_history updated row]
    I --> J[Update place_id and last_confirmed_at]
    J --> K[Responder: updated location]
```

Negative cases:

| Case | Example | Current behavior |
|---|---|---|
| Object not stored | `I moved umbrella to car` | Error: Object not found |
| Missing location | `I moved charger` | Missing location or extraction failure |
| Missing object | `moved to drawer` | Missing item or extraction failure |
| Wrong intent classification | `charger to table` | May be STORE_LOCATION or UPDATE depending mode/rule |

Design notes:

- `UPDATE` expects the object to already exist.
- If the object does not exist, it does not create a new memory.
- History is recorded before the location is changed.

### 8.6 DELETE

Purpose:

Deactivate an object memory.

Positive examples:

| User input | Expected extraction | Expected result |
|---|---|---|
| `Remove passport from my list` | object=`passport` | Mark passport memory inactive |
| `I threw away the old charger` | object=`charger` | Deactivate charger memory |
| `Forget my umbrella` | object=`umbrella` | Deactivate umbrella memory |

Workflow:

```mermaid
flowchart TD
    A[DELETE extraction] --> B{Object present?}
    B -- No --> C[Error: No object specified for deletion]
    B -- Yes --> D[db.deactivate_memory]
    D --> E{Active memory found?}
    E -- No --> F[Error: Object not found]
    E -- Yes --> G[Insert deleted history row]
    G --> H[Set is_active = 0]
    H --> I[Responder: removed from memory]
```

Negative cases:

| Case | Example | Current behavior |
|---|---|---|
| Object not found | `Forget passport` when no active passport exists | Error: Object not found |
| Missing object | `Forget it` | Missing item or clarification |
| User wants reminder deletion | `Remove milk reminder` | Current DELETE is location-memory oriented unless dashboard delete endpoint is used |
| Hard delete desired | User expects row removed | Current chat delete deactivates memory, does not hard-delete |

Design notes:

- Chat delete uses soft deletion for memories by setting `is_active = 0`.
- Dashboard memory delete uses hard delete by id.
- Reminder delete is available through `/api/reminders/{reminder_id}` rather than natural-language chat intent.

### 8.7 UNKNOWN

Purpose:

Handle unclear input safely.

Positive example:

| User input | Expected result |
|---|---|
| `maybe office thing later` | Ask the user to rephrase |

Workflow:

```mermaid
flowchart TD
    A[No reliable intent] --> B[UNKNOWN extraction]
    B --> C[handle_unknown]
    C --> D[requires_clarification = true]
    D --> E[Responder asks user to rephrase]
```

Negative cases:

| Case | Example | Current behavior |
|---|---|---|
| Real intent but unsupported wording | `office time helmet please` | May become UNKNOWN |
| LLM unavailable | Ollama request fails | Returns NLU extraction error |
| Malformed LLM output | Invalid JSON | Retries once, then errors if still invalid |
| Low confidence in Auto mode | Ambiguous extraction below threshold | Asks user to rephrase |

Design notes:

- This is safer than writing uncertain data.
- In a memory system, false writes can be worse than asking one extra clarification.

## 9. Dashboard and Direct Delete Workflows

The UI also uses dashboard endpoints.

```mermaid
flowchart TD
    A[GET /api/dashboard] --> B[db.get_dashboard_snapshot]
    B --> C[db.get_memories]
    B --> D[db.get_reminders]
    B --> E[db.get_recent_history]
    C --> F[Dashboard JSON]
    D --> F
    E --> F

    G[DELETE /api/memories/id] --> H[db.delete_memory_by_id]
    H --> I[Hard delete memory]
    I --> J[Prune unused place chain]

    K[DELETE /api/reminders/id] --> L[db.delete_reminder_by_id]
    L --> M[Hard delete reminder]
```

Positive cases:

| Endpoint | Positive result |
|---|---|
| `GET /api/dashboard` | Returns memories, reminders, history, and counts |
| `DELETE /api/memories/{id}` | Deletes memory row and prunes unused places |
| `DELETE /api/reminders/{id}` | Deletes reminder row |

Negative cases:

| Endpoint | Negative result |
|---|---|
| Delete missing memory id | HTTP 404 Memory not found |
| Delete missing reminder id | HTTP 404 Reminder not found |
| Dashboard DB issue | FastAPI returns server error |

## 10. Login Workflow

The project now has a simple local single-user login. It uses a signed HTTP-only cookie rather than a database-backed user table.

```mermaid
flowchart TD
    A[User opens /] --> B{Valid session cookie?}
    B -- Yes --> C[Return main app]
    B -- No --> D[Redirect to /login]
    D --> E[User submits username and password]
    E --> F[POST /api/login]
    F --> G{Credentials match config?}
    G -- No --> H[401 Invalid username or password]
    G -- Yes --> I[Create HMAC-signed session token]
    I --> J[Set HTTP-only cookie]
    J --> K[Redirect browser to /]

    L[Protected API request] --> M{Valid session cookie?}
    M -- No --> N[401 Login required]
    M -- Yes --> O[Run requested handler]

    P[User clicks Log out] --> Q[POST /api/logout]
    Q --> R[Delete session cookie]
    R --> S[Redirect to /login]
```

Protected routes:

| Route | Protection |
|---|---|
| `/` | Redirects to `/login` if not authenticated |
| `/api/dashboard` | Returns 401 without a valid session |
| `/chat` | Returns 401 without a valid session |
| `/api/memories/{id}` | Returns 401 without a valid session |
| `/api/reminders/{id}` | Returns 401 without a valid session |

Default local credentials:

```text
username: admin
password: remindly
```

Production-style override:

```bash
export MEMORYOS_USERNAME="your-user"
export MEMORYOS_PASSWORD="your-password"
export MEMORYOS_AUTH_SECRET="a-long-random-secret"
```

Why this approach:

- It fits the local-first single-user app.
- It avoids adding a user database before the project needs one.
- The cookie is HTTP-only, so frontend JavaScript cannot read it.
- The token is signed with HMAC, so tampering is rejected.

Limitations:

- This is not a multi-user auth system.
- Passwords are config/env-based, not stored as hashed user records.
- For internet deployment, use HTTPS and a strong `MEMORYOS_AUTH_SECRET`.
- For multiple users, add a `users` table with hashed passwords and per-user memory ownership.

## 11. Positive and Negative Path Summary

```mermaid
flowchart TD
    A[User input] --> B{Extraction success?}
    B -- No --> C[Error or clarification]
    B -- Yes --> D{Confidence ok?}
    D -- No --> E[Ask user to rephrase]
    D -- Yes --> F{Required fields present?}
    F -- No --> G[Missing field message]
    F -- Yes --> H{DB operation success?}
    H -- No --> I[Error response]
    H -- Yes --> J[Formatted success reply]
```

Positive path:

```text
clear user input -> correct extraction -> valid schema -> required fields present -> handler succeeds -> response generated
```

Negative path:

```text
unclear user input -> low confidence or missing fields -> clarification instead of unsafe DB write
```

## 12. Interview Explanation: Full Workflow

You can explain the project like this:

> The system starts with a FastAPI `/chat` endpoint. The user sends text and a mode. If the mode is Auto, the system lets the NLU determine the intent. If the user selects a mode, the app maps that mode to a forced intent. The NLU first tries deterministic rules because common commands should be fast, testable, and reliable. If no rule matches, it calls Ollama with a strict JSON schema prompt. The extracted JSON is normalized and validated before the app routes it to the correct handler.

Then continue:

> The handler layer contains one function per intent. Store-location writes object memories into SQLite and creates a place chain. Query-location searches object memories using SQLite FTS5. Store-reminder inserts one reminder row per item. Query-reminder retrieves either all reminders or reminders filtered by a normalized trigger. Update modifies an existing memory and writes history. Delete deactivates an object memory. Finally, the responder turns the handler result into a natural language answer.

And connect it to reliability:

> The system uses positive and negative gates. Positive paths write or retrieve data. Negative paths avoid unsafe writes by checking extraction errors, low confidence, missing fields, object-not-found cases, and empty retrieval results. This matters because in a memory assistant, storing wrong information is more harmful than asking the user to clarify.

## 13. Interview Questions Based on Workflow

### Q1. Why did you use a rule-first NLU pipeline?

Because common memory commands are predictable. Rule-first extraction gives deterministic behavior, easier tests, lower latency, and fewer LLM calls.

### Q2. Why keep an LLM fallback?

The LLM fallback improves flexibility when the user writes something outside the known regex patterns. It helps the system handle natural language without manually writing every possible rule.

### Q3. What is the main risk in this architecture?

The main risk is bad extraction. If the NLU drops or mislabels information before storage, retrieval cannot recover it later.

### Q4. How do you protect against bad extraction?

The app validates the schema, normalizes fields, checks confidence, checks required fields in forced mode, and asks for clarification when extraction is not reliable.

### Q5. Why is trigger normalization important?

Trigger normalization makes storage and retrieval use the same key. For example, `whenever i am leaving for office` and `i am leaving for office` both normalize to `leaving for office`.

### Q6. Why are reminder items stored separately?

Separate rows allow each item to be displayed, deleted, completed, prioritized, or categorized independently.

### Q7. Why does `object` still exist when reminders use `items`?

`object` is kept for backward compatibility. It stores the first item. The `items` array stores the full multi-item reminder list.

### Q8. What happens when a queried object is not found?

The query handler returns a successful handler result with `found=False`, and the responder says it could not find any record for that object.

### Q9. What happens when an update object is not found?

The update handler returns an error because update expects an existing active memory. It does not silently create a new memory.

### Q10. What would you improve next?

I would add semantic retrieval for aliases, duplicate reminder detection, more trigger normalization rules, reminder completion through chat, and structured evaluation metrics for NLU accuracy.

## 14. Key Takeaways

- The project is a local-first personal memory assistant.
- The workflow is rule-first, LLM-fallback, handler-routed, SQLite-backed, and response-formatted.
- Positive paths store or retrieve cleanly extracted data.
- Negative paths prevent unsafe writes or explain missing data.
- The most important reliability boundary is NLU extraction.
- The `bike keys` issue was fixed at the extraction boundary, not in retrieval.
- The project is RAG-like because it retrieves stored memory records to generate answers, but it is more structured than document RAG.
