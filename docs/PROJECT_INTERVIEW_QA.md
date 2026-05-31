# memoryOS AI Project Interview Notes and Q&A

## 1. Project Overview

memoryOS AI is a local-first personal memory and reminder assistant. It helps a user remember where physical objects are kept and what they need to carry or buy during specific situations.

Example location memory:

```text
I kept my passport in the grey drawer under the TV
```

The system extracts:

```json
{
  "intent": "STORE_LOCATION",
  "object": "passport",
  "location_chain": ["grey drawer"],
  "context_note": "under the TV"
}
```

Example event reminder:

```text
whenever i am leaving for office remind me to take helmet, bike keys.
```

The system extracts:

```json
{
  "intent": "STORE_REMINDER",
  "object": "helmet",
  "items": ["helmet", "bike keys"],
  "trigger": {
    "type": "event",
    "value": "leaving for office"
  }
}
```

The application is built as a local-first system. It uses FastAPI for the API layer, SQLite for persistence, SQLite FTS5 for fuzzy object search, and Ollama/LLM-based extraction as a fallback for flexible natural language.

## 2. High-Level Architecture

The project has a simple pipeline:

```text
User message
  -> FastAPI /chat endpoint
  -> NLU extraction
  -> Intent-specific handler
  -> SQLite database
  -> Response formatter
  -> User reply
```

Key modules:

| File | Responsibility |
|---|---|
| `app/main.py` | FastAPI app, request validation, chat mode handling, route orchestration |
| `agent/nlu.py` | Rule-based extraction, LLM/Ollama fallback, schema normalization |
| `agent/prompts.py` | System prompt and retry prompt for structured LLM extraction |
| `app/handlers.py` | Business logic for each intent |
| `app/database.py` | SQLite setup, inserts, updates, deletes, FTS search |
| `app/responder.py` | Converts handler results into human-readable replies |
| `app/schema.sql` | Database schema |
| `tests/` | Regression tests for NLU, reminders, DB behavior |

The project was migrated from a flat script layout into a package-based layout. There are no root-level compatibility modules now; application code lives in folders:

| Package | Responsibility |
|---|---|
| `app/` | FastAPI routes, config, schemas, database access, handlers, response formatting |
| `agent/` | Regex-first NLU, LLM prompts, tool routing, agent workflow helpers |
| `memory/` | Memory service and retrieval wrappers |
| `tasks/` | Reminder/task service wrappers |
| `rag/` | Local document loading, chunking, embeddings, vector store, and retrieval |
| `frontend/` | Optional Streamlit frontend scaffold |
| `static/` | Current browser UI |
| `data/` | Local runtime data such as `data/memoryos.db` and sample notes |

The app is run with:

```bash
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

## 3. Intent Types

The system supports these intents:

| Intent | Purpose | Example |
|---|---|---|
| `STORE_LOCATION` | Save where an object is kept | `I kept my passport in the drawer` |
| `QUERY_LOCATION` | Ask where an object is | `Where is my passport?` |
| `STORE_REMINDER` | Save a reminder item | `Remind me to buy milk` |
| `QUERY_REMINDER` | Ask for reminders | `What do I need to buy?` |
| `UPDATE` | Update object location | `I moved charger to the living room` |
| `DELETE` | Remove a memory | `Forget my old charger` |
| `UNKNOWN` | Ask for clarification | Unclear user input |

## 4. Where This Connects to RAG

This project is not a classic document-based RAG system where chunks of PDFs or web pages are embedded and retrieved. But it follows the same core pattern:

```text
Extract useful knowledge
  -> Store it in a retrievable memory layer
  -> Retrieve relevant records for a user query
  -> Generate a final answer from retrieved context
```

For object-location queries, SQLite FTS5 acts as the retrieval layer. It supports fuzzy search over object names, aliases, and context notes.

For reminders, retrieval is structured rather than vector-based. The system uses fields like `trigger_type` and `trigger_value` to retrieve relevant reminders.

Example:

```text
Stored trigger: leaving for office
Query trigger: leaving for office
Retrieved items: helmet, bike keys
```

In interview terms, this is closer to a structured memory retrieval system than a vector-only RAG system.

## 5. Original Reminder Bug

The bug appeared with this user input:

```text
whenever i am leaving for office remind me to take helmet, bike keys.
```

Expected behavior:

```text
Store two reminders:
- helmet
- bike keys
```

Actual behavior:

```text
Only helmet was stored, or the full multi-item reminder was not extracted correctly.
```

The user noticed that `bike keys` got rejected or dropped.

## 6. Root Cause Analysis

The issue was in the extraction layer, not in the database or handler.

The reminder handler already supported multiple items:

```python
items = extracted.get("items") or ([object_name] if object_name else [])
```

That means if the NLU produced:

```python
["helmet", "bike keys"]
```

the handler could store both reminders.

The problem was that the NLU rule did not match the sentence because the regex only supported:

```text
before
when
while
```

It did not support:

```text
whenever
```

So this worked:

```text
before leaving for office remind me to take helmet, bike keys
```

But this failed:

```text
whenever i am leaving for office remind me to take helmet, bike keys
```

There was a second issue in the LLM prompt. The prompt schema had only:

```json
"object": "string or null"
```

It did not explicitly include:

```json
"items": ["helmet", "bike keys"]
```

So if the rule-based path failed and the app fell back to the LLM, the model could return only the first object:

```json
"object": "helmet"
```

That caused `bike keys` to be lost before storage.

## 7. Why It Was an Ingestion Failure, Not a Retrieval Failure

In RAG-style systems, people often blame retrieval when an answer is incomplete. But here the missing item was never stored correctly.

That means the failure happened during ingestion:

```text
User text
  -> NLU extraction failed to capture all items
  -> DB stored incomplete data
  -> Later retrieval could only return what existed
```

No retrieval strategy can return `bike keys` if `bike keys` was never written into the database.

This is an important interview point:

> In retrieval-augmented systems, answer quality depends heavily on ingestion quality. If the extraction step drops an entity before storage, retrieval cannot recover it later.

## 8. Fix Implemented

The fix had three parts.

### 8.1 Add `whenever` to Trigger Normalization

Before:

```python
lowered = re.sub(r"^(?:before|when|while|if)\s+", "", lowered)
```

After:

```python
lowered = re.sub(r"^(?:before|when|whenever|while|if)\s+", "", lowered)
```

This ensures phrases like:

```text
whenever i am leaving for office
```

can normalize to:

```text
leaving for office
```

### 8.2 Add `whenever` to Event Reminder Regexes

Before:

```python
r"^(?:before|when|while)\s+(?P<trigger>.+?)\s+remind\s+me\s+to\s+(?:take|bring|carry)\s+(?P<objects>.+?)[.!?]?$"
```

After:

```python
r"^(?:before|when|whenever|while)\s+(?P<trigger>.+?)\s+remind\s+me\s+to\s+(?:take|bring|carry)\s+(?P<objects>.+?)[.!?]?$"
```

This was applied in both relevant paths:

- Auto extraction path
- Forced Store Reminder mode path

### 8.3 Add `items` to the LLM Prompt Schema

The prompt now tells the model to return all reminder items:

```json
{
  "object": "helmet",
  "items": ["helmet", "bike keys"]
}
```

The reason for keeping both `object` and `items`:

- `object` keeps backward compatibility with existing handlers.
- `items` supports multi-item reminders.
- `object` stores the first item.
- `items` stores the complete list.

## 9. Why This Solution Was Chosen

The selected solution was small, focused, and aligned with the existing design.

The bug was not in the database because the database could store multiple reminder rows.

The bug was not in the reminder handler because the handler already looped over `items`.

The bug was not in response formatting because the response formatter could display multiple reminders.

The bug was at the NLU boundary. Therefore, the fix belonged in `agent/nlu.py` and `agent/prompts.py`.

This avoided unnecessary changes to storage, handlers, API contracts, or UI behavior.

## 10. Why Not Use Only the LLM?

Using only the LLM would make the system more flexible, but less deterministic.

For common commands like:

```text
remind me to take X before Y
```

rule-based extraction is better because it is:

- faster
- cheaper
- offline-friendly
- predictable
- easy to test
- less likely to silently change output format

The LLM is useful as a fallback for flexible language, but the core reminder flows should be deterministic where possible.

## 11. Why Not Store `helmet, bike keys` as One Reminder?

Storing the full phrase as one item would be easier, but it creates a worse user experience.

Bad output:

```text
For leaving for office, remember to carry:
- helmet, bike keys
```

Better output:

```text
For leaving for office, remember to carry:
- helmet
- bike keys
```

Separate rows are better because each item can later be:

- displayed separately
- deleted separately
- marked complete separately
- categorized separately
- prioritized separately

That is why the system splits reminder items and stores them independently.

## 12. Why Not Change `object` Into an Array?

Changing `object` from a string to an array would break existing code and tests.

The safer schema evolution is:

```json
{
  "object": "helmet",
  "items": ["helmet", "bike keys"]
}
```

This keeps old code working while allowing new multi-item behavior.

In interview terms:

> I chose backward-compatible schema evolution instead of a breaking schema change.

## 13. Testing Strategy

A regression test was added for the exact failure case:

```python
def test_whenever_event_reminder_splits_items(self):
    extracted = extract_with_rules(
        "whenever i am leaving for office remind me to take helmet, bike keys."
    )

    self.assertIsNotNone(extracted)
    self.assertEqual(extracted["intent"], "STORE_REMINDER")
    self.assertEqual(extracted["trigger"], {"type": "event", "value": "leaving for office"})
    self.assertEqual(extracted["items"], ["helmet", "bike keys"])
    self.assertEqual(extracted["object"], "helmet")
```

Tests run:

```bash
python tests/test_nlu_rules.py
python tests/test_reminder_workflow.py
```

The tests verify:

- `whenever` is accepted
- trigger is normalized to `leaving for office`
- multiple items are preserved
- first item remains available as `object`
- reminder workflow still stores and retrieves multiple items

## 14. End-to-End Flow After Fix

User says:

```text
whenever i am leaving for office remind me to take helmet, bike keys.
```

NLU extracts:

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

Handler receives:

```python
items = ["helmet", "bike keys"]
```

Database stores:

```text
item=helmet, trigger_value=leaving for office
item=bike keys, trigger_value=leaving for office
```

Later, user asks:

```text
i am leaving for office what are the things i should carry
```

System responds:

```text
For leaving for office, remember to carry:
- helmet
- bike keys
```

## 15. Interview-Style Explanation

You can explain the issue like this:

> I built a local-first memory and reminder assistant with a hybrid NLU pipeline. Known high-confidence patterns are handled through deterministic rules, and an LLM/Ollama path is used as a fallback for flexible natural language. The user reported that in the reminder "whenever i am leaving for office remind me to take helmet, bike keys", the item "bike keys" was not stored.

Then explain the failure:

> I traced the issue through the pipeline and found that the storage layer already supported multiple reminder items. The handler loops over an `items` array and inserts each item separately. The real problem was in the NLU extraction layer. The regex supported "before", "when", and "while", but not "whenever", so the sentence did not match the deterministic parser. Also, the LLM prompt schema only had a single `object` field, so the fallback path could collapse a multi-item reminder into just the first item.

Then explain the fix:

> I fixed it by adding "whenever" to the event-reminder regex and trigger normalization. I also added an `items` field to the LLM prompt schema and examples, so the fallback path preserves all reminder items. Finally, I added a regression test using the exact failed utterance.

Then explain the design choice:

> I chose this because the failure was at the extraction boundary, not in storage or retrieval. Fixing extraction was the smallest correct change. I also kept `object` as the first item for backward compatibility and added `items` as the full list for multi-item behavior.

## 16. Common Interview Questions and Answers

### Q1. What problem does this project solve?

It solves personal memory recall. Users can store where they kept physical objects and create reminders tied to events, such as leaving for office or going to the market. Later, the system retrieves the relevant memory or reminder and returns a natural language answer.

### Q2. Is this a RAG project?

It is not classic document RAG, but it follows a retrieval-augmented memory pattern. The system extracts structured facts from user input, stores them in SQLite, retrieves relevant records using FTS or structured filters, and generates a final answer from the retrieved records.

### Q3. What is the difference between this and traditional RAG?

Traditional RAG often works with unstructured documents, embeddings, vector search, and chunk retrieval. This project works mostly with structured personal memory records. Retrieval is done using SQLite FTS5 for object memories and structured trigger filters for reminders.

### Q4. Where did the `bike keys` bug happen?

It happened in the NLU extraction layer. The reminder text started with `whenever`, but the regex only supported `before`, `when`, and `while`. Because the rule did not match, the item list was not extracted reliably.

### Q5. Why was it not a database issue?

The database can store multiple reminder rows, and the handler already loops over the `items` array. If the NLU produces `["helmet", "bike keys"]`, both items are stored correctly. So the problem happened before the database step.

### Q6. Why was it not a retrieval issue?

Retrieval can only return data that was stored. Since `bike keys` was dropped during extraction, it was never written to the database. So the failure was ingestion-related, not retrieval-related.

### Q7. What did you change in the code?

I added `whenever` to the event reminder regexes and trigger normalization in `agent/nlu.py`. I also updated the LLM prompt in `agent/prompts.py` to include an `items` array for reminder items. Finally, I added a regression test for the exact failed sentence.

### Q8. Why did you update both rules and prompt?

Rules handle common patterns reliably. The prompt handles fallback cases when rules do not match. Updating both makes the deterministic path correct and makes the LLM fallback more reliable.

### Q9. Why use a hybrid rule plus LLM approach?

Rules are best for common, predictable commands because they are deterministic and testable. LLMs are useful for more flexible or unexpected wording. The hybrid design gives reliability for common flows and flexibility for open-ended language.

### Q10. What are the disadvantages of regex-based NLU?

Regex rules can miss language variations if they are not explicitly covered. For example, the original regex missed `whenever`. As the number of patterns grows, maintenance can become harder. That is why tests and fallback LLM extraction are useful.

### Q11. What are the disadvantages of LLM-only NLU?

LLM-only extraction can be inconsistent, slower, and harder to test. It can also silently return incomplete JSON or collapse multiple entities into one field if the schema is not clear.

### Q12. Why keep `object` if you added `items`?

The existing system expected `object` to be a string. Removing or changing it would break compatibility. Keeping `object` as the first item and adding `items` as the full list allows multi-item support without breaking old behavior.

### Q13. Why split items into separate reminders?

Separate reminders are easier to display, delete, complete, categorize, and prioritize. It also produces a cleaner response when the user asks what to carry.

### Q14. What is trigger normalization?

Trigger normalization converts different phrases for the same event into a common value. For example, `whenever i am leaving for office`, `before leaving for office`, and `i am leaving for office` can all become `leaving for office`.

### Q15. Why is trigger normalization important?

It improves retrieval. If reminders are stored under different variations of the same trigger, later queries may not match. A canonical trigger value makes storage and lookup consistent.

### Q16. How do you validate LLM output?

The app normalizes and validates the JSON schema before routing it to handlers. It checks that the intent is valid, confidence is numeric, location chains are lists, and trigger types are allowed.

### Q17. What happens if confidence is too low?

In Auto mode, if confidence is below the configured threshold, the app asks the user to rephrase instead of writing uncertain data into the database.

### Q18. Why is this important?

Because this is a memory system. Incorrect writes are worse than uncertain reads. If the system stores bad data, the user may trust an incorrect memory later.

### Q19. What kind of testing did you use?

I used focused regression tests for NLU rules and reminder workflows. The tests check extraction results, trigger normalization, multi-item splitting, and storage/retrieval behavior.

### Q20. What would you improve next?

Possible improvements:

- Add more natural language variants for event reminders.
- Add structured evaluation data for NLU accuracy.
- Add deduplication so the same reminder is not stored repeatedly.
- Add reminder completion status in the UI.
- Add embeddings for semantic object search if FTS is not enough.
- Add entity-level confidence scores for each extracted item.
- Add better disambiguation when multiple memories match.

## 17. Advanced Interview Questions

### Q21. If you were scaling this to many users, what would you change?

I would move from a local SQLite-only setup to a user-scoped database design, add authentication, encrypt sensitive memory data, and introduce proper migrations. Depending on scale, I might use Postgres with full-text search or pgvector for semantic retrieval.

### Q22. How would you handle privacy?

This project is local-first, which is already privacy-friendly. For production, I would add encryption at rest, avoid sending personal data to third-party APIs, and give users control over deletion and export.

### Q23. How would you measure NLU accuracy?

I would create a labeled utterance dataset with expected intents and fields, then measure:

- intent accuracy
- object extraction accuracy
- trigger extraction accuracy
- item-list extraction accuracy
- false write rate
- clarification rate

### Q24. How would you improve recall for object search?

I would combine SQLite FTS5 with aliases, recency ranking, and possibly embeddings. FTS handles lexical matches well, while embeddings can help with semantic matches like `specs` versus `glasses`.

### Q25. How would you prevent duplicate reminders?

Before insertion, I would check for an active reminder with the same normalized item and trigger. If one exists, either skip insertion or update the existing reminder.

### Q26. What is the most important engineering lesson from this bug?

The most important lesson is that extraction quality controls downstream retrieval quality. In a memory or RAG system, dropped entities at ingestion time become invisible later. Good schema design, normalization, and regression tests are essential.

## 18. Short Version for Interviews

Use this if the interviewer asks for a quick summary:

> I built a local-first personal memory assistant using FastAPI, SQLite, FTS5, and a hybrid NLU pipeline. It stores object locations and event-based reminders. A bug appeared when the user said, "whenever i am leaving for office remind me to take helmet, bike keys." The system dropped "bike keys". I traced the issue and found the database and handler already supported multiple items; the failure was in NLU. The regex handled "before", "when", and "while", but not "whenever". Also, the LLM prompt only had a single `object` field, so fallback extraction could return only "helmet". I fixed it by adding "whenever" to the event regex and trigger normalization, adding an `items` array to the prompt schema, and writing a regression test for the exact failed utterance. The key takeaway is that in RAG-like memory systems, retrieval quality depends on ingestion quality.

## 19. One-Minute Architecture Answer

> The app has a FastAPI `/chat` endpoint in `app/main.py`. The request goes to `agent/nlu.py`, which first tries deterministic rules and then falls back to an Ollama LLM with a structured JSON prompt. The extracted intent is routed to handlers in `app/handlers.py`, such as `handle_store_reminder` or `handle_query_location`. Data is stored in SQLite through `app/database.py`. Object memories use FTS5 for fuzzy retrieval, while reminders use structured trigger fields. `app/responder.py` formats the retrieved data into a natural language answer.

## 20. Strong Closing Statement

> I treated the issue as a pipeline debugging problem. I checked whether the failure was in parsing, storage, retrieval, or response formatting. The evidence showed the item was dropped before storage, so I fixed the extraction contract instead of changing unrelated layers. I also added tests to protect the behavior. That is the kind of debugging approach I would use in a production RAG system: isolate the failing stage, fix the smallest responsible component, and add evaluation coverage so it does not regress.

## 21. Architecture Walkthrough Using a Strong Interview Structure

This is not a list of unknowns that still need discovery. It is a strong way to explain the system in an interview. For this project, most of these layers are already concrete. The only area that is still relatively light in the current implementation is logging and monitoring.

If an interviewer asks for architecture, a strong structure is:

```text
Request Entry
Routing/API Layer
NLU / Intent Detection
Entity Extraction
Search/Retrieval Layer
Ranking & Confidence
Response Formatting
Fallback Handling
Error Boundaries
Logging & Monitoring
```

### Q27. How would you explain the architecture from request entry to final answer?

I would explain it as a layered pipeline. A request enters through the FastAPI `/chat` endpoint, the API layer validates the request and optional chat mode, the NLU layer extracts structured intent and entities, the handler layer routes the request to business logic, the database layer stores or retrieves data, and the responder formats the result into a natural language answer. That structure shows the system as a sequence of responsibilities rather than a single block of code.

### Q28. What is the request entry layer in this project?

The request entry point is the FastAPI app in `app/main.py`. The user sends a JSON request to `/chat` with `text` and optionally `mode`. That is the first boundary where external input enters the system. There are also dashboard endpoints for reading live state and deleting memories or reminders.

In interview terms:

> The request entry layer is the HTTP boundary. It accepts user input, validates the request shape, and passes clean data into the internal pipeline.

### Q29. What does the routing or API layer do?

The API layer lives mainly in `app/main.py`. Its job is to: 

- validate request fields
- normalize the selected chat mode
- call the NLU layer
- apply confidence rules
- route the request to the correct handler
- return a typed response

It does not directly implement storage or extraction logic. That separation is useful because the API layer stays thin and orchestration-focused.

### Q30. What is the NLU or intent-detection layer?

The NLU layer is implemented in `agent/nlu.py`. It determines what the user is trying to do, such as:

- store a location
- query a location
- store a reminder
- query reminders
- update a memory
- delete an entry

This layer uses a hybrid strategy:

- deterministic rule-based extraction for high-confidence patterns
- Ollama LLM fallback for more flexible natural language

That means intent detection is not fully model-dependent. Common patterns are handled predictably, and only ambiguous or open-ended phrasing needs the LLM path.

### Q31. What is the entity-extraction layer?

Entity extraction is also handled in `agent/nlu.py`, but it is conceptually separate from intent detection.

Intent answers:

```text
What action should the system take?
```

Entity extraction answers:

```text
What structured data is needed to perform that action?
```

Examples:

- for location storage: `object`, `location_chain`, `context_note`
- for reminders: `object`, `items`, `trigger.type`, `trigger.value`
- for updates: `object`, `location_chain`

This separation is important because a system can detect the right intent but still extract the wrong entities. Many bugs in memory or RAG-style systems happen at the entity-extraction boundary.

### Q32. What is the search or retrieval layer?

The retrieval layer is in `app/database.py`.

For object memories:

- SQLite stores structured memory rows
- SQLite FTS5 retrieves likely object matches
- place hierarchy is reconstructed from the stored place chain

For reminders:

- retrieval is field-based rather than vector-based
- queries can filter by `trigger_type` and `trigger_value`
- example: `leaving for office` retrieves only carry-related reminders for that event

So this project has two retrieval styles:

- fuzzy lexical retrieval for object memory
- structured retrieval for reminders

### Q33. How do ranking and confidence work here?

There are two different ideas here:

1. NLU confidence
2. Retrieval ranking

NLU confidence comes from the extraction layer. In Auto mode, low-confidence requests are rejected and the user is asked to rephrase instead of writing uncertain data.

Retrieval ranking is used mainly for object search. SQLite FTS5 ranks matches using BM25 and the system also prefers more recently confirmed entries.

So confidence protects ingestion quality, while ranking improves retrieval quality.

### Q34. What is the response-formatting layer?

The response-formatting layer is `app/responder.py`. It converts handler results into user-facing language.

Examples:

- location answers become sentences like `Your passport is in grey drawer > living room.`
- reminder queries become lists
- event-based reminder queries become contextual responses like:

```text
For leaving for office, remember to carry:
- helmet
- bike keys
- id card
```

This layer is important because internal data structures should stay clean and machine-friendly, while the final user reply should be readable and natural.

### Q35. What is the fallback-handling strategy?

Fallback handling happens mainly in `agent/nlu.py`.

The system first tries deterministic rules. If no high-confidence rule matches, it falls back to an Ollama LLM call with a strict JSON schema prompt. If the returned JSON is malformed, it retries once with an even stricter prompt.

So the fallback stack is:

```text
rules
  -> LLM structured extraction
  -> retry with stricter prompt
  -> error if extraction still fails
```

That is a good design for local assistants because it keeps common operations fast and testable, while still supporting flexible input.

### Q36. What are the error boundaries in this system?

The main error boundaries are:

- request validation in the FastAPI layer
- schema validation after NLU extraction
- confidence thresholding before uncertain writes
- handler-level checks such as missing object or missing location
- DB lookup failures like object not found
- API-level delete endpoints returning `404` when an ID does not exist

This matters because each boundary stops bad data from silently flowing into the next stage.

A strong interview answer is:

> I try to put validation at every layer boundary, not just at the API edge. That reduces silent corruption and makes debugging more local.

### Q37. What would you say about logging and monitoring?

This is the one area that is still lighter in the current local-first version.

Today, the project mainly relies on:

- explicit error messages returned to the client
- raw utterance storage for memory writes
- regression tests for behavior protection

If I were productionizing it, I would add:

- structured request logs
- intent distribution metrics
- low-confidence rate tracking
- reminder write success/failure counts
- retrieval miss rate
- latency measurement for rules versus LLM fallback
- audit views for delete and update operations

So the honest interview answer is:

> The current system has basic observable behavior and tests, but full monitoring is still a next-step production concern. I would instrument each pipeline stage so I could see where failures cluster: request entry, extraction, storage, retrieval, or formatting.

### Q38. What is the strongest short architecture answer using this structure?

> The request enters through FastAPI. The API layer validates the request and routes it into a hybrid NLU layer that first uses deterministic rules and then falls back to Ollama for flexible extraction. That layer detects intent and extracts entities like object name, reminder items, location chain, and event trigger. The handler layer applies business logic. For retrieval, object memories use SQLite plus FTS5, while reminders use structured trigger filters. Retrieval quality is controlled through confidence thresholds and ranking. The response formatter converts results into natural language. Fallbacks, validation checks, and tests act as error boundaries. Logging and monitoring are still light in the current local-first version, but the architecture is already cleanly separated for production-style instrumentation later.

## 19. Evaluation Design

The project now has a dedicated evaluation dataset in:

```text
evaluation/eval_dataset.jsonl
```

It contains 60 cases across these splits:

| Split | Purpose |
|---|---|
| `smoke` | Basic must-pass examples for each major intent |
| `core` | Main product behavior, including owner-aware documents and event reminders |
| `edge` | Compact or unusual inputs that should still work |
| `negative` | Ambiguous inputs that should not create bad entries |
| `stateful` | Multi-turn or database-dependent behavior |

Intent coverage:

| Intent | Count |
|---|---:|
| `STORE_LOCATION` | 17 |
| `STORE_REMINDER` | 13 |
| `QUERY_LOCATION` | 6 |
| `QUERY_OBJECTS_IN_LOCATION` | 5 |
| `QUERY_REMINDER` | 6 |
| `UPDATE` | 4 |
| `DELETE` | 4 |
| `UNKNOWN` | 5 |

There are two runners:

```bash
python evaluation/run_nlu_eval.py
python evaluation/run_stateful_eval.py
```

The stateless runner checks rule-based NLU behavior. The stateful runner creates temporary SQLite databases and validates product flows like duplicate confirmation, similar-document clarification, and reminder duration follow-ups.

### How I Designed The Evaluation

I did not design the dataset as just a list of happy-path examples. I split it around real failure modes in this app:

- intent classification correctness
- slot extraction correctness
- multi-item reminder extraction
- owner-aware documents, such as `mom's passport` versus `my passport`
- reverse location lookup, such as `what is in my drawer`
- duplicate and similar-object clarification
- reminder duration follow-ups, such as `once`, `forever`, `for 7 days`, and `until 2026-05-30`
- negative inputs that should ask clarification instead of writing bad data

Example negative cases:

```text
where passport kept in drawer
drawer passport maybe office tomorrow
delete it
Where is it?
```

These are important because a memory assistant should prefer asking a clarification over saving or deleting the wrong thing.

### Why Regex-First NLU

I chose regex-first NLU because this app has a small set of high-value, repeated commands:

```text
I kept X in Y
Where is X?
Remind me to take X before Y
What is in Y?
Delete X
```

For these patterns, deterministic rules are better than an LLM-only approach because they are:

- fast
- offline-friendly
- easy to test
- predictable
- explainable in interviews
- safer for write operations

The LLM/Ollama fallback is still useful for flexible phrasing, but I do not want every write operation to depend on a generative model. The rule-first approach gives reliability for known workflows and flexibility for unknown phrasing.

A strong interview answer:

> I used regex-first NLU because the product has a bounded command surface. For common actions like storing a location or adding an event reminder, deterministic extraction is faster, cheaper, offline-friendly, and easier to regression test. I still kept an LLM fallback for flexible language, but write safety is protected by schema normalization, confidence thresholds, semantic safety checks, and evaluation cases.

### Where Regex-First Fails

Regex-first NLU fails when the user says something understandable but outside the covered patterns.

Example:

```text
10th markscard at drawer
```

This is understandable to a human, but in Auto mode it may need the LLM fallback unless the user selects Store Location mode.

Another earlier failure was:

```text
whenever i am leaving for office remind me to take helmet, bike keys
```

The original regex supported `before`, `when`, and `while`, but not `whenever`. Because the extraction rule failed, the app could drop `bike keys`.

That is why the evaluation dataset includes regression cases for exact wording that previously failed.

Interview framing:

> The weakness of regex is recall. It is precise for known forms but can miss natural variants. I handled that by keeping an LLM fallback, adding forced modes for user intent, and expanding the evaluation dataset whenever a real failure appeared.

### Where LLM-Only NLU Would Fail

An LLM-only extractor would be more flexible, but it creates different risks:

- it can return malformed JSON
- it can omit secondary items
- it may normalize too aggressively
- it may hallucinate missing fields
- it is slower than rules
- it needs the model/server to be available
- it is harder to make deterministic tests pass

For a personal memory app, silent bad writes are more dangerous than asking the user to rephrase. That is why the system uses deterministic rules first and only then falls back to the LLM path.

### Metrics I Track

I would not track only one accuracy number. I would track several metrics by pipeline stage:

| Metric | What It Measures |
|---|---|
| Intent accuracy | Did the app choose the correct action? |
| Object slot accuracy | Did it extract the right item/document? |
| Location slot accuracy | Did it extract the right location chain? |
| Reminder item accuracy | Did it preserve all reminder items? |
| Trigger accuracy | Did it normalize event triggers correctly? |
| Negative safety rate | Did ambiguous inputs avoid unsafe writes? |
| Stateful flow pass rate | Did duplicate/similar/reminder-duration flows behave correctly? |
| Regression pass rate | Did previously broken examples stay fixed? |

Current runner results:

```text
python evaluation/run_nlu_eval.py
Checked 51 stateless cases: 51 passed, 0 failed

python evaluation/run_stateful_eval.py
Checked 8 stateful/pending cases: 8 passed, 0 failed

python evaluation/run_api_eval.py
API eval passed: family assignment flow
```

### Regression Cases

Some important regression cases are:

| Case | Why It Matters |
|---|---|
| `whenever i am leaving for office remind me to take helmet, bike keys` | Multi-item event reminder should not drop `bike keys` |
| `remind me to carry protein powder before going to gym` | Reverse event-reminder syntax should create an event trigger |
| `what are the things kept in my first floor living room drawer` | Reverse location lookup should return all objects in a place |
| `What's on my grocery list?` | Should remain `QUERY_REMINDER`, not become a location query |
| `mom's passport` and `passport` | Owner-aware documents should not overwrite each other |
| `where passport kept in drawer` | Broken sentence should ask clarification instead of writing bad data |
| `delete it` | Vague delete should not remove anything |
| `until 2026-05-30` | Date-based reminder duration should parse consistently |

### Interview-Ready Evaluation Answer

> I designed the evaluation around both NLU correctness and product behavior. The stateless dataset checks intent and slot extraction for commands like storing locations, querying reminders, owner-aware documents, and reverse location lookup. I also added negative examples because in a memory assistant, avoiding bad writes is as important as accepting good inputs. For multi-turn flows, I added a stateful runner that seeds a temporary SQLite database and checks duplicate confirmation, similar-document clarification, and reminder duration handling. This lets me measure not just whether the parser is correct, but whether the actual app behavior is safe and consistent.

### Interview Questions And Answers About Evaluation

#### Q39. Why did you create an evaluation dataset instead of relying only on unit tests?

Unit tests verify specific functions. The evaluation dataset gives a broader product-level view of expected behavior. It lets me test intent coverage, slot extraction, safety cases, and regression examples in a consistent format.

#### Q40. Why separate stateless and stateful evaluation?

Stateless NLU tests only need a user sentence and expected extraction. Stateful behavior needs database setup or pending chat state. For example, duplicate confirmation only happens if the same document already exists. That is why I use `run_nlu_eval.py` for extraction, `run_stateful_eval.py` for database-dependent flows, and `run_api_eval.py` for API-level family assignment behavior.

#### Q41. What does a negative test mean in this project?

A negative test is an input where the safest behavior is not to write, update, or delete anything. For example, `drawer passport maybe office tomorrow` is too ambiguous. The correct behavior is to ask for clarification.

#### Q42. How do you decide whether to normalize and accept versus ask clarification?

I use three buckets:

| Bucket | Example | Behavior |
|---|---|---|
| Clear | `I kept passport in drawer` | Accept |
| Minor grammar issue | `remind to take protein powder before leaving for gym` | Normalize and accept |
| Ambiguous/risky | `where passport kept in drawer` | Ask clarification |

The decision is based on risk. If the app might save or delete the wrong thing, it should ask the user.

#### Q43. How do you know this is not overfitted to examples?

The dataset mixes exact regression examples, common user phrasing, edge cases, and negative cases. It also tests behavior at different layers: NLU extraction, database handlers, and stateful product flows. Over time, I would keep adding real failed utterances to the dataset.

#### Q44. What would you add next to evaluation?

I would add:

- latency measurements for rule path versus LLM fallback
- per-intent precision and recall reports
- confusion matrix for intent classification
- generated paraphrase tests reviewed manually before promotion into the core dataset
- broader API flows for user-scoped data isolation and notification behavior
