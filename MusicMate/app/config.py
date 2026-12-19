"""Configuración central: lee las claves del archivo .env."""
import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip()
LASTFM_API_KEY = os.getenv("LASTFM_API_KEY", "").strip()
TICKETMASTER_API_KEY = os.getenv("TICKETMASTER_API_KEY", "").strip()

DEFAULT_CITY = os.getenv("DEFAULT_CITY", "Las Palmas").strip()
DEFAULT_COUNTRY = os.getenv("DEFAULT_COUNTRY", "ES").strip()
MCP_URL = os.getenv("MCP_URL", "").strip()

DB_PATH = BASE_DIR / "data" / "db.json"
STATIC_DIR = BASE_DIR / "static"


PROVIDER = os.getenv("LLM_PROVIDER", "lmstudio").strip().lower()
if PROVIDER not in {"lmstudio", "openai"}:
    raise ValueError("LLM_PROVIDER debe ser lmstudio u openai")
LOCAL = PROVIDER == "lmstudio"
MODEL = os.getenv("LOCAL_MODEL", "").strip() if LOCAL else OPENAI_MODEL
BASE_URL = "http://127.0.0.1:1234/v1" if LOCAL else "https://api.openai.com/v1"
TOKEN = os.getenv("LMSTUDIO_TOKEN", "").strip() or "lm-studio"
MODEL_LABEL = ("LM Studio · " + (MODEL or "automático")) if LOCAL else MODEL


def keys_status() -> dict:
    return {
        **({} if LOCAL else {"openai": bool(OPENAI_API_KEY)}),
        "lastfm": bool(LASTFM_API_KEY),
        "ticketmaster": bool(TICKETMASTER_API_KEY),
    }
