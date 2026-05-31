# memoryOS AI

A **local-first personal memory and reminder assistant**. Store where physical objects are kept and set condition-based reminders—completely on your device, no cloud required.

## Features

- 🏠 **Location Memory**: "I kept my passport in the grey drawer under the TV" → system remembers
- 📝 **Smart Reminders**: "Remind me to take helmet when leaving for office" → event-triggered reminders
- 👥 **Family Workspace**: Share memories and reminders with family members (all local)
- 🧠 **Natural Language**: Talk like you normally do—rule-based NLU + Ollama LLM fallback
- 🔍 **Fuzzy Search**: Find objects even with partial or misspelled names (SQLite FTS5)
- 🔎 **Semantic Retrieval API**: Search memories and reminders together by related words like "documents in drawer" or "office things to bring"
- 🔐 **Private by Default**: Data stays on your device, no tracking

## Quick Start (5 minutes)

### Prerequisites

- **Python 3.11+**
- **Ollama** (for offline LLM extraction) — [Download](https://ollama.ai)
- **Git** (to clone this repo)

### 1. Install & Setup

```bash
# Clone the repo
git clone https://github.com/yourusername/memoryos-ai.git
cd memoryos-ai

# Create virtual environment
python3 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt
```

### 2. Prepare Ollama

```bash
# Download the lightweight model (one-time)
ollama pull qwen2.5:0.5b

# Start Ollama in the background or separate terminal
ollama serve
# You should see: "Listening on localhost:11434"
```

### 3. Run memoryOS AI

```bash
# From the project directory, with venv activated:
make run
# Or manually:
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

### 4. Open in Browser

Navigate to **http://localhost:8000**

- **Username**: `admin`
- **Password**: `remindly`

(Change these in `.env` for actual use)

You can also create a new account from the Register tab. The first user in a new workspace becomes the family admin.

## Usage Examples

### Store a location memory
```
"I kept my passport in the grey drawer under the TV"
```

### Query a location
```
"Where is my passport?"
```

### Semantic retrieval API
Use the API endpoint:

```bash
curl "http://127.0.0.1:8000/api/search?q=documents%20in%20drawer"
```

Semantic search is local-first. It expands common aliases and related words across object names, owners, locations, reminder items, and triggers.

### Set a reminder
```
"Remind me to buy milk"
"When I leave for office, remind me to take my helmet and keys"
"Remind me to take my medication at 12 pm"
```

### Query reminders
```
"What do I need to buy?"
"What should I carry when leaving for office?"
"I am leaving for home"
```

When an event reminder is shown, memoryOS AI asks whether to complete it:

```
User: I am leaving for home
Assistant: For leaving for home, remember to carry:
- You need to buy vegetables
Reply 'done' to complete these reminders, or 'keep' to leave them active.
User: done
```

### Assign a family task
```
"Remind supriya to buy vegetables before leaving for home"
```

Supriya sees the task as assigned to her. The creator sees it as a task they assigned.

## Configuration

Copy `.env.example` to `.env` and customize:

```bash
cp .env.example .env
nano .env  # Edit with your preferred editor
```

**Key settings:**
- `OLLAMA_MODEL`: Change to a different model if desired
- `MEMORYOS_USERNAME`, `MEMORYOS_PASSWORD`: Your login credentials
- `MEMORYOS_AUTH_SECRET`: Should be a random string in production
- `MEMORYOS_DB_PATH`: SQLite database location, defaults to `data/memoryos.db`
- `STALE_DAYS`: How old before a memory is marked stale
- `MIN_CONFIDENCE`: Extraction confidence threshold

See `.env.example` for all options.

## Project Structure

```text
memoryos-ai/
├── app/
│   ├── main.py              # FastAPI entrypoint: uvicorn app.main:app
│   ├── schemas.py           # API request/response schemas
│   ├── database.py          # SQLite database operations
│   ├── handlers.py          # Intent handler orchestration
│   ├── responder.py         # Natural language response formatting
│   ├── schema.sql           # Database schema definition
│   └── config.py            # Configuration loader
│
├── memory/
│   ├── memory_service.py    # Store/query/update/delete memory workflows
│   └── memory_retriever.py  # Lexical + semantic memory search
│
├── rag/
│   ├── document_loader.py   # Local note/document loading
│   ├── chunker.py           # Text chunking
│   ├── embedder.py          # Local deterministic embedding helper
│   ├── vector_store.py      # In-memory vector store
│   └── retriever.py         # RAG retrieval pipeline
│
├── agent/
│   ├── nlu.py               # Regex-first NLU + Ollama fallback
│   ├── prompts.py           # LLM extraction prompts
│   ├── tools.py             # Tool functions exposed to agent workflows
│   ├── router.py            # Tool routing
│   └── workflow.py          # Multi-step tool execution
│
├── tasks/
│   └── task_service.py      # Reminder/task workflows
│
├── frontend/
│   └── streamlit_app.py     # Optional Streamlit frontend scaffold
│
├── data/
│   ├── sample_notes/        # Example local documents for RAG
│   └── memoryos.db       # Local SQLite database, created at runtime
│
├── tests/                   # Test suite
├── evaluation/              # Evaluation datasets and runners
├── static/                  # Current browser dashboard assets
├── docs/                    # Interview notes, diagrams, and design docs
├── README.md
├── Makefile
├── requirements.txt
├── Dockerfile
└── .env.example
```

Application code lives inside packages. New code should import from `app.*`, `agent.*`, `memory.*`, `tasks.*`, and `rag.*`.

## Development

### Run Tests

```bash
# NLU rule-based extraction tests (no Ollama needed)
python -m pytest tests/test_nlu_rules.py -v

# All tests (requires Ollama running)
make test
```

### Evaluate Dataset

```bash
# Test NLU extraction against eval_dataset.jsonl
python evaluation/run_nlu_eval.py

# Test stateful workflows (multi-turn chat)
python evaluation/run_stateful_eval.py

# Test FastAPI family assignment and reminder completion flow
python evaluation/run_api_eval.py
```

### Run with Live Reload

```bash
make run  # Automatically reloads on file changes
```

## Architecture

### Request Flow

```
User Input
    ↓
FastAPI /chat endpoint (app/main.py)
    ↓
NLU Extraction (agent/nlu.py: rules → Ollama fallback)
    ↓
Intent Recognition & Routing (app/main.py)
    ↓
Intent Handler (app/handlers.py)
    ↓
SQLite Database (app/database.py)
    ↓
Natural Language Response Formatter (app/responder.py)
    ↓
JSON Response
```

### Data Model

**Location Memories**
- `object_name`: What (e.g., "passport")
- `location_chain`: Where (e.g., ["grey drawer", "under TV"])
- `owner`: Who owns it (e.g., "mom", or null for self)
- `confidence`: How confident the extraction was

**Reminders**
- `item`: What to remember
- `trigger_type`: "event", "time", or "manual"
- `trigger_value`: When (e.g., "leaving for office")
- `scope`: "once", "recurring", or "until_date"
- `assigned_to`: Which family member

## Troubleshooting

### "ConnectionError: Failed to connect to Ollama"

Ollama isn't running. Start it in a separate terminal:
```bash
ollama serve
```

### "Model not found: qwen2.5:0.5b"

Pull the model first:
```bash
ollama pull qwen2.5:0.5b
```

### Database locked

SQLite allows only one writer. If you see "database is locked":
- Stop all running instances of memoryOS AI
- Delete `data/memoryos.db` if corrupted (⚠️ loses data)
- Restart

### Static files (HTML) not loading

Ensure you're running from the project root:
```bash
pwd  # Should end in /memoryos-ai
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

## Production Considerations

This is a **personal/local-first system**. For production deployment:

1. **Change all secrets** in `.env` (MEMORYOS_AUTH_SECRET, MEMORYOS_PASSWORD)
2. **Use a reverse proxy** (nginx) for HTTPS
3. **Backup your DB** regularly (`cp data/memoryos.db data/memoryos.db.backup`)
4. **Monitor Ollama state** — ensure it stays healthy
5. **Set resource limits** — Ollama uses CPU; adjust model size if needed

## Advanced Configuration

### Use a Different LLM Model

```bash
# See available models:
ollama list

# Pull a different one (e.g., larger, more accurate):
ollama pull mistral

# Update .env:
OLLAMA_MODEL=mistral
```

### Customize NLU Rules

Edit `agent/nlu.py` to add domain-specific patterns. Examples:
- Alias normalization (e.g., "almirah" → "cabinet")
- Location shortcuts (e.g., "office desk" → specific location)
- Reminder categories (e.g., "grocery", "health")

### Multi-User Family Workspace

memoryOS AI supports multiple family members sharing memories and assigning reminders.

To create a family:
1. Open `/login`
2. Use the Register tab
3. Enter a username, password, display name, and family name

To invite another member:
1. Sign in as a family admin
2. Open the Family page or the Family Members panel
3. Create an invite code
4. Share the code with the family member
5. The member opens `/login`, chooses Join, enters the invite code, and creates their own username/password

Shared memories are visible to the family. Reminders can be assigned to a specific family member, and the dashboard can filter tasks by:

- Assigned to me
- Assigned by me
- All family tasks

## Demo Script

Try this flow after starting the app:

```text
1. Register as alice with family name Home.
2. Create an invite code from the Family panel.
3. Join with another browser/session as supriya using that invite code.
4. As alice: remind supriya to buy vegetables before leaving for home.
5. Reply: forever.
6. As supriya: I am leaving for home.
7. Reply: done.
```

Expected behavior:

- Alice sees the reminder as assigned by her.
- Supriya sees the reminder as assigned to her.
- `I am leaving for home` triggers the reminder without needing extra wording.
- `done` marks the reminder completed and removes it from pending tasks.

## Time Reminder Execution

Time-based reminders are checked by the browser while the app is open:

- The UI polls `/api/reminders/due`.
- Due reminders appear in the dashboard under `Due Now`.
- If browser notification permission is granted, memoryOS AI also shows a system notification.
- Use the `Done` button to complete the reminder.

This keeps the app local-first and avoids requiring a separate background worker for the current version.

## Testing & Evaluation

The project includes a comprehensive evaluation dataset in `evaluation/eval_dataset.jsonl` with cases for:

- **Smoke tests**: Basic functionality (must pass)
- **Core tests**: Main product behavior
- **Edge cases**: Unusual but valid input
- **Negative cases**: Should ask clarification or reject
- **Stateful flows**: Multi-turn chat state handling
- **Future cases**: Planned features

See [evaluation/README.md](evaluation/README.md) for details.

## Contributing

Have ideas? Found a bug?

1. Open an issue describing the problem
2. Create a test case in `evaluation/eval_dataset.jsonl`
3. Run `python evaluation/run_nlu_eval.py` to validate
4. Submit a PR with the fix

## License

[Specify your license here]

## Support

- 📖 Read [PROJECT_INTERVIEW_QA.md](docs/PROJECT_INTERVIEW_QA.md) for detailed Q&A
- 🔄 See [WORKFLOW_DIAGRAMS_AND_USE_CASES.md](docs/WORKFLOW_DIAGRAMS_AND_USE_CASES.md) for workflow diagrams
- 💬 Open an issue on GitHub

---

**Built with ❤️ as a local-first memory system for people who want to remember things their way.**
