---
description: "Extend Remindly evaluation dataset with new test cases covering safety, stateful flows, and real-time data scenarios"
name: "Extend Evaluation Dataset"
argument-hint: "Describe test case category or edge case scenario (e.g., owner-aware edge case, ambiguous location, stateful duplicate)"
agent: "agent"
---

# Extend Remindly Evaluation Dataset

You are helping extend the Remindly evaluation dataset (`eval_dataset.jsonl`). The dataset tests a local-first personal memory and reminder assistant with two core use cases:

1. **Location Memory**: Store and query where objects are kept (location chains, nested storage, owner-aware items like "mom's passport")
2. **Reminders**: Store and query items to buy/carry with event-based triggers (e.g., "remind me to take helmet when leaving for office")

## Core Intent Types

- `STORE_LOCATION`: Save where an item is kept
- `QUERY_LOCATION`: Ask where an item is  
- `QUERY_OBJECTS_IN_LOCATION`: Reverse lookup—what's in a place
- `STORE_REMINDER`: Create a reminder for shopping/carrying
- `QUERY_REMINDER`: List reminders, optionally filtered by event/trigger
- `UPDATE`: Move an item to a new location
- `DELETE`: Remove a memory
- `UNKNOWN`: Input too ambiguous; ask for clarification

## Dataset Structure (JSONL Format)

Each case is a JSON object with:

```json
{
  "id": "loc_store_001",
  "split": "smoke",
  "category": "store_location",
  "text": "I kept my passport in the grey drawer under the TV",
  "mode": "auto",
  "expected_intent": "STORE_LOCATION",
  "expected": {
    "object": "passport",
    "items": ["passport"],
    "location_chain": ["grey drawer under the TV"],
    "trigger": {"type": null, "value": null}
  },
  "checks": ["intent", "object", "location_present"],
  "notes": "Basic positive location memory."
}
```

### Key Fields

- **id**: Unique stable identifier (e.g., `loc_store_001`, `rem_duration_005`)
- **split**: Test category
  - `smoke`: Must-pass baseline behavior
  - `core`: Main product quality
  - `edge`: Unusual but supported input (compact syntax, rare patterns)
  - `negative`: Should reject or ask clarification (vague objects, ambiguous writes)
  - `stateful`: Requires seeded database or multi-turn chat state
  - `future`: Expected behavior for planned features
- **category**: Specific test focus (e.g., `store_location`, `owner_aware_document`, `event_reminder`, `reminder_duration_followup`)
- **text**: User input
- **mode**: UI context
  - `auto`: Natural language mode (intent auto-detection)
  - `store_location`, `query_location`, `store_reminder`, `query_reminder`, `update`, `delete`: Forced-mode shortcuts
  - `pending_reminder_duration`: Follow-up state for duration selection
- **expected_intent**: The NLU intent that should be detected
- **expected**: Extraction details (object, items, location_chain, trigger, optional owner, scope, expires_at)
- **expected_behavior**: Optional. High-level outcome (e.g., `ASK_CLARIFICATION`, `SET_SCOPE_ONCE`, `NORMALIZE_AND_ACCEPT`)
- **checks**: List of assertion keys for validation (e.g., `intent`, `object`, `location_chain_exact`, `safety_rejects_vague_object`)
- **notes**: Human-readable rationale
- **requires_llm_fallback**: True if regex-only NLU cannot handle this case
- **context_note**: Optional field for contextual information added by the system

## Test Case Naming Convention

Use descriptive category names:

**Location tests:**
- `store_location` → basic save
- `store_location_nested` → location chains split by "which is in"
- `store_location_multi_object` → multiple items in same location
- `owner_aware_document` → "mom's passport" vs "my passport"
- `query_location` → ask where item is
- `query_objects_in_location` → reverse lookup
- `ambiguous_location_write` → vague object ("it", "something")
- `unparsed_location_write` → broken syntax

**Reminder tests:**
- `store_reminder` → shopping/carry reminders
- `event_reminder` → triggered by actions ("leaving for office")
- `reminder_duration_followup` → parsing "once", "forever", "for 7 days"
- `event_reminder_query` → retrieve by trigger
- `ambiguous_reminder` → missing item or too vague
- `grammar_normalization` → slightly broken but understandable

**Other:**
- `update_location` → move item
- `delete_memory` → remove memory
- `intent_collision` → regression guard (e.g., "What's on my grocery list?" should stay QUERY_REMINDER, not QUERY_OBJECTS_IN_LOCATION)

## Quality Checklist Before Adding

- [ ] **Unique ID**: Does not conflict with existing cases
- [ ] **Clear split**: Is the split (smoke/core/edge/negative/stateful) justified?
- [ ] **Text authenticity**: User input sounds natural and representative
- [ ] **Intent correctness**: Is `expected_intent` accurate for this text?
- [ ] **Extraction completeness**: All relevant fields in `expected` are populated
- [ ] **Checks specificity**: `checks` list matches the case's verification needs
- [ ] **Notes clarity**: Future reader understands why this case exists
- [ ] **Edge case coverage**: Does it fill a gap in safety, stateful, or real-time scenarios?

## Adding New Test Cases

### Step 1: Identify the Gap
Review existing cases in each category. Look for:
- **Safety**: Missing negative cases (ambiguous writes, vague pronouns like "it", over-generalized objects like "something")
- **Stateful**: Multi-turn flows (duplicate detection, clarification follow-ups, duration follow-ups)
- **Real-time data**: Family/owner awareness, location normalization (e.g., "living room" vs "livingroom"), object aliases

### Step 2: Draft the Case
Create a JSON object following the structure above. Start with:
1. Assign a unique ID following the pattern: `<intent_shorthand>_<split>_<sequence>` (e.g., `loc_store_015`, `rem_query_006`)
2. Write natural user text
3. Decide the split based on:
   - Smoke → essential baseline behavior
   - Core → important product functionality
   - Edge → unusual phrasing or compact syntax
   - Negative → should not write, should ask clarification
   - Stateful → requires seeded DB or multi-turn chat state
4. Populate expected extraction
5. List assertion keys in `checks`

### Step 3: Validate
- Can the current NLU handle this case? Add `"requires_llm_fallback": true` if not.
- Is it a regression guard? Add `expected_behavior` comment.
- Does it test real-world user data patterns?

### Step 4: Append to eval_dataset.jsonl
Add one line per case (no pretty-printing). Example:

```
{"id":"loc_store_015","split":"edge","category":"store_location_multilevel_nested",...}
```

## Critical Edge Cases to Cover

### 1. Safety / Negative Cases
- **Vague objects**: "it", "something", "that thing" → should ask clarification
- **Ambiguous triggers**: "remind me" without item → reject
- **Over-specific without meaning**: Store without extractable location

### 2. Stateful Flows
- **Duplicate detection**: Saving "passport in drawer" twice → ask confirmation
- **Clarification follow-ups**: "Which passport?" after detecting ambiguity
- **Duration follow-ups**: After "remind me to carry helmet when leaving for office" → offer "once", "forever", "for N days"

### 3. Real-Time Data Mapping
- **Owner awareness**: "my passport" vs "mom's passport" → separate entries
- **Alias normalization**: "mothers" → "mom", "living room" → "livingroom"
- **Multi-level nesting**: "12th markscard in blue file in sister's almirah" → split location chain
- **Context binding**: "protein powder before gym" → event trigger extraction

## Expected Validation Flow

Once you add cases:

1. **NLU Rules Test**: Run `python evaluation/run_nlu_eval.py` to validate regex-based extraction
2. **Stateful Integration Test**: Run `python evaluation/run_stateful_eval.py` to test chat state and multi-turn flows
3. **Dashboard Verification**: Manually paste cases into the web UI to verify database writes and response formatting

## When Unsure

If a test case:
- **Seems like an edge case**: Check if similar cases exist in the `edge` split. If not, add it there.
- **Uncovers a bug**: Mark as `future` if the feature isn't implemented yet.
- **Requires specific seeding**: Mark split as `stateful` and document the seeding in `notes`.
- **Is ambiguous**: Always prefer conservative extraction. Add a negative case that rejects it.

---

## Example: Adding a New Case

**Goal**: Add a case for owner-aware reminder (e.g., "remind me to bring protein powder for my sister's gym session")

1. Identify gap: Current coverage has `event_reminder` but not cross-owner event reminders.
2. Draft:
   ```json
   {
     "id": "rem_store_011",
     "split": "core",
     "category": "event_reminder_multi_owner",
     "text": "remind me to bring protein powder for my sister's gym session",
     "mode": "auto",
     "expected_intent": "STORE_REMINDER",
     "expected": {
       "object": "protein powder",
       "items": ["protein powder"],
       "location_chain": [],
       "context_note": "bring for family member",
       "trigger": {"type": "event", "value": "my sister's gym session"},
       "owner": "sister"
     },
     "checks": ["intent", "object", "trigger", "owner_identity"],
     "notes": "Cross-owner event reminder; should associate with sister but trigger on user awareness."
   }
   ```
3. Validate: Can NLU extract "owner", "object", and "trigger"? If not, mark `requires_llm_fallback`.
4. Append to `eval_dataset.jsonl`

---

Now, **describe the test case category or edge case scenario you want to add**.
