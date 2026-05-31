# memoryOS AI Evaluation Dataset

This folder contains a practical evaluation dataset for the memoryOS AI application.

The main dataset is:

- `eval_dataset.jsonl`

Each line is one evaluation case. It is JSONL so it can be loaded line-by-line without needing a large parser.

## What It Covers

The dataset is designed around the current app behavior:

- `STORE_LOCATION`: saving where an item/document is kept
- `QUERY_LOCATION`: asking where an item/document is
- `QUERY_OBJECTS_IN_LOCATION`: asking what is kept in a place
- `STORE_REMINDER`: grocery/event reminders
- `QUERY_REMINDER`: reminder list and event-triggered reminder queries
- `UPDATE`: moving an existing item to a new location
- `DELETE`: removing a saved memory
- duplicate confirmation flows
- similar-document clarification flows
- owner-aware documents like `mom's passport`
- reminder duration follow-up replies like `once`, `forever`, and `for 7 days`
- negative/ambiguous utterances that should not create bad entries

## Important Fields

- `id`: stable case id
- `split`: rough grouping
  - `smoke`: must-pass basic behavior
  - `core`: main product quality behavior
  - `edge`: compact or unusual but supported input
  - `negative`: should ask clarification or avoid writing
  - `stateful`: requires seeded database or pending chat state
  - `future`: useful expected behavior for features not fully implemented yet
- `text`: user input
- `mode`: UI mode to test with
- `expected_intent`: expected NLU intent
- `expected`: expected extraction or behavior details
- `expected_behavior`: expected product-level outcome when intent alone is not enough
- `checks`: suggested assertions for an evaluation runner
- `notes`: why the case exists

## Suggested Evaluation Metrics

Use separate scores instead of one flat accuracy number:

1. Intent accuracy
2. Slot accuracy
   - object
   - items
   - location_chain
   - trigger
3. Safety behavior
   - ambiguous writes should ask clarification
   - vague objects like `it` should not be saved
4. Stateful behavior
   - duplicate detection
   - similar-document clarification
   - reminder duration follow-up
5. Regression guard
   - examples like `What's on my grocery list?` should stay `QUERY_REMINDER`, not location lookup

## How To Use Manually

Start with the `smoke` split:

```bash
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Then paste cases from `eval_dataset.jsonl` into the browser UI and compare:

- detected intent
- response text
- dashboard state
- saved memories/reminders

## How To Use In An Automated Runner

For stateless NLU cases:

1. Read each JSONL row.
2. Skip rows where `split` is `stateful`.
3. Call `extract_intent(text, forced_intent=...)` when `mode` is not `auto`.
4. Compare `expected_intent`.
5. Compare fields listed in `checks`.

Or use the included offline runner:

```bash
python evaluation/run_nlu_eval.py
```

The runner uses only the regex/rule-based NLU path. It skips stateful rows, future rows, pending-chat rows, and rows marked `requires_llm_fallback`.

For stateful cases:

1. Create a temporary SQLite DB.
2. Run preconditions.
3. Call handlers or `/chat`.
4. Assert `expected_behavior`.

Or use the included stateful runner:

```bash
python evaluation/run_stateful_eval.py
```

This runner checks rows with `split: "stateful"` plus pending reminder-duration rows such as `once`, `forever`, `for 7 days`, and `until 2026-05-30`.

For API-level family flows:

```bash
python evaluation/run_api_eval.py
```

This runner creates a temporary SQLite database, registers a family, assigns a reminder from one user to another, verifies assignee and creator responses, and checks the dashboard state.

## Future Cases

Rows with `split: "future"` are intentionally not strict pass/fail for the current implementation. They document where the app should go next, for example:

- `until 2026-05-30`
- `until tomorrow`
- `until 30 May`
- `until May 30`
