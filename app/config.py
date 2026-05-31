# memoryOS AI Configuration
import os

OLLAMA_MODEL = "qwen2.5:0.5b"
OLLAMA_BASE_URL = "http://localhost:11434"
DB_PATH = os.getenv("MEMORYOS_DB_PATH", os.getenv("WHERETHINGS_DB_PATH", "data/memoryos.db"))
STALE_DAYS = 30
MIN_CONFIDENCE = 0.7

# Local single-user login. Override these with environment variables before
# running the app if you want different credentials.
AUTH_USERNAME = os.getenv("MEMORYOS_USERNAME", os.getenv("WHERETHINGS_USERNAME", "admin"))
AUTH_PASSWORD = os.getenv("MEMORYOS_PASSWORD", os.getenv("WHERETHINGS_PASSWORD", "remindly"))
AUTH_SECRET = os.getenv("MEMORYOS_AUTH_SECRET", os.getenv("WHERETHINGS_AUTH_SECRET", "change-this-local-secret"))
AUTH_COOKIE_NAME = "memoryos_session"
AUTH_SESSION_SECONDS = int(os.getenv("MEMORYOS_SESSION_SECONDS", os.getenv("WHERETHINGS_SESSION_SECONDS", "86400")))
