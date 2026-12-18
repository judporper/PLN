"""Almacenamiento local en JSON (perfil, playlists, artistas favoritos, conciertos).

Lo usan tanto el servidor MCP como los endpoints REST de la web, así que
siempre se lee y escribe del disco para que ambos vean lo mismo.
"""
import copy
import json
import os
import threading
from datetime import date, datetime, timedelta
from urllib.parse import quote

from .config import DB_PATH

_lock = threading.RLock()
DEFAULT_DB = {
    "profile": {},
    "playlists": {"Mi playlist": []},
    "favorite_artists": [],
    "concerts": [],
}


def _load() -> dict:
    data = None
    if DB_PATH.exists():
        try:
            data = json.loads(DB_PATH.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            data = None
    if not isinstance(data, dict):
        data = copy.deepcopy(DEFAULT_DB)
    for key, value in DEFAULT_DB.items():
        data.setdefault(key, copy.deepcopy(value))
    return data


def _save(data: dict) -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = DB_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, DB_PATH)


def _same(a: str, b: str) -> bool:
    return a.strip().lower() == b.strip().lower()


# ---------- utilidades ----------
def calendar_url(title: str, day: str, location: str = "", details: str = "") -> str:
    """Enlace 'añadir a Google Calendar' (evento de día completo)."""
    start = datetime.strptime(day, "%Y-%m-%d").date()
    end = start + timedelta(days=1)
    return (
        "https://calendar.google.com/calendar/render?action=TEMPLATE"
        f"&text={quote(title)}&dates={start:%Y%m%d}/{end:%Y%m%d}"
        f"&location={quote(location)}&details={quote(details)}"
    )


def days_until(day: str) -> int:
    return (datetime.strptime(day, "%Y-%m-%d").date() - date.today()).days


# ---------- estado completo ----------
def get_state() -> dict:
    with _lock:
        return _load()


# ---------- perfil ----------
def update_profile(**fields) -> dict:
    with _lock:
        data = _load()
        for key, value in fields.items():
            if value not in (None, "", []):
                data["profile"][key] = value
        _save(data)
        return data["profile"]


# ---------- playlists ----------
def add_song(playlist: str, song: dict) -> bool:
    with _lock:
        data = _load()
        songs = data["playlists"].setdefault(playlist, [])
        if any(_same(s["title"], song["title"]) and _same(s["artist"], song["artist"]) for s in songs):
            return False
        songs.append(song)
        _save(data)
        return True


def remove_song(playlist: str, title: str, artist: str = "") -> bool:
    with _lock:
        data = _load()
        songs = data["playlists"].get(playlist, [])
        keep = [s for s in songs if not (_same(s["title"], title) and (not artist or _same(s["artist"], artist)))]
        if len(keep) == len(songs):
            return False
        data["playlists"][playlist] = keep
        _save(data)
        return True


# ---------- artistas favoritos ----------
def add_artist(name: str) -> bool:
    with _lock:
        data = _load()
        if any(_same(a["name"], name) for a in data["favorite_artists"]):
            return False
        data["favorite_artists"].append({"name": name.strip()})
        _save(data)
        return True


def remove_artist(name: str) -> bool:
    with _lock:
        data = _load()
        keep = [a for a in data["favorite_artists"] if not _same(a["name"], name)]
        if len(keep) == len(data["favorite_artists"]):
            return False
        data["favorite_artists"] = keep
        _save(data)
        return True


# ---------- conciertos guardados ----------
def save_concert(concert: dict) -> bool:
    with _lock:
        data = _load()
        if any(c["id"] == concert["id"] for c in data["concerts"]):
            return False
        if not concert.get("calendar_url") and concert.get("date"):
            concert["calendar_url"] = calendar_url(
                concert["name"], concert["date"], f'{concert.get("venue", "")} {concert.get("city", "")}'.strip()
            )
        data["concerts"].append(concert)
        data["concerts"].sort(key=lambda c: c.get("date") or "9999")
        _save(data)
        return True


def remove_concert(concert_id: str) -> bool:
    with _lock:
        data = _load()
        keep = [c for c in data["concerts"] if c["id"] != concert_id]
        if len(keep) == len(data["concerts"]):
            return False
        data["concerts"] = keep
        _save(data)
        return True
