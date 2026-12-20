"""Configuración central: lee las claves del archivo .env."""
import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip()
TICKETMASTER_API_KEY = os.getenv("TICKETMASTER_API_KEY", "").strip()

DEFAULT_CITY = os.getenv("DEFAULT_CITY", "Las Palmas").strip()
DEFAULT_COUNTRY = os.getenv("DEFAULT_COUNTRY", "ES").strip()
MCP_URL = os.getenv("MCP_URL", "").strip()

DB_PATH = BASE_DIR / "data" / "db.json"
STATIC_DIR = BASE_DIR / "static"


PROVIDER = os.getenv("LLM_PROVIDER", "lmstudio").strip().lower()
if PROVIDER not in {"lmstudio", "groq", "openai"}:
    raise ValueError("LLM_PROVIDER debe ser lmstudio (local, gratis), groq (nube, gratis) u openai (de pago)")
LOCAL = PROVIDER == "lmstudio"

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile").strip()
TOKEN = os.getenv("LMSTUDIO_TOKEN", "").strip() or "lm-studio"

if LOCAL:
    MODEL = os.getenv("LOCAL_MODEL", "").strip()          # vacío = el primer modelo cargado en LM Studio
    BASE_URL = os.getenv("LMSTUDIO_URL", "http://127.0.0.1:1234/v1").strip()
    API_KEY = TOKEN
    MODEL_LABEL = "LM Studio · " + (MODEL or "automático")
elif PROVIDER == "groq":
    MODEL, BASE_URL, API_KEY = GROQ_MODEL, "https://api.groq.com/openai/v1", GROQ_API_KEY
    MODEL_LABEL = "Groq · " + MODEL
else:
    MODEL, BASE_URL, API_KEY = OPENAI_MODEL, "https://api.openai.com/v1", OPENAI_API_KEY
    MODEL_LABEL = "OpenAI · " + MODEL


def keys_status() -> dict:
    llm = {"groq": {"groq": bool(GROQ_API_KEY)}, "openai": {"openai": bool(OPENAI_API_KEY)}}.get(PROVIDER, {})
    return {
        **llm,
        "ticketmaster": bool(TICKETMASTER_API_KEY),
    }
