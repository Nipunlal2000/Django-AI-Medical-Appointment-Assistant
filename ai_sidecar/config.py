from pathlib import Path
from urllib.parse import urlsplit

from decouple import config


def local_url(name, default):
    url = config(name, default=default)
    parsed = urlsplit(url)
    if (
        parsed.scheme != "http" or parsed.hostname not in {"localhost", "127.0.0.1"}
        or not parsed.port or parsed.username or parsed.password or parsed.query or parsed.fragment
    ):
        raise ValueError(f"{name} must be a local HTTP URL with an explicit port")
    return url


MCP_SERVER_URL = local_url("MCP_SERVER_URL", "http://127.0.0.1:8001/mcp")
DJANGO_API_URL = local_url("DJANGO_API_URL", "http://127.0.0.1:8000/api/").rstrip("/") + "/"
INTERNAL_API_TOKEN = config("INTERNAL_API_TOKEN", default="").strip()
GROQ_API_KEY = config("GROQ_API_KEY", default="").strip()
GROQ_MODEL = config("GROQ_MODEL", default="").strip() or "openai/gpt-oss-20b"
DIALOGFLOW_PROJECT_ID = config("DIALOGFLOW_PROJECT_ID", default="").strip()
GOOGLE_APPLICATION_CREDENTIALS = config("GOOGLE_APPLICATION_CREDENTIALS", default="").strip()
NLU_MIN_CONFIDENCE = config("NLU_MIN_CONFIDENCE", default=0.7, cast=float)
USER_TIMEZONE = config("USER_TIMEZONE", default="UTC")
EMBEDDING_MODEL = config("EMBEDDING_MODEL", default="all-MiniLM-L6-v2").strip()
CHROMA_DB_PATH = Path(__file__).resolve().parent.parent / config("CHROMA_DB_PATH", default="chroma_db")
AI_REQUEST_TIMEOUT = config("AI_REQUEST_TIMEOUT", default=30, cast=int)
MAX_MESSAGE_LENGTH = config("MAX_MESSAGE_LENGTH", default=2000, cast=int)
MAX_TOOL_CALLS = config("MAX_TOOL_CALLS", default=5, cast=int)


def require_token():
    if not INTERNAL_API_TOKEN:
        raise ValueError("Set INTERNAL_API_TOKEN in .env before starting the sidecar")
    return INTERNAL_API_TOKEN
