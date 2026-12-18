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


def keys_status() -> dict:
    return {
        "openai": bool(OPENAI_API_KEY),
        "lastfm": bool(LASTFM_API_KEY),
        "ticketmaster": bool(TICKETMASTER_API_KEY),
    }
