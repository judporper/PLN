"""Servidor MCP propio (FastMCP): música (Deezer), conciertos (Ticketmaster) y datos locales.

Se puede usar de dos formas:
  * Integrado: la app lo conecta en memoria (por defecto).
  * Aparte:    python -m app.mcp_server   ->  http://127.0.0.1:8001/mcp
"""
import asyncio
import random
from collections import Counter
from typing import Any

import httpx
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

from . import storage
from .config import TICKETMASTER_API_KEY

mcp = FastMCP(
    name="MusicMate",
    instructions="Herramientas para descubrir música, buscar conciertos y gestionar la playlist, "
    "los artistas favoritos y los conciertos guardados del usuario.",
)

DEEZER_URL = "https://api.deezer.com"  # API pública: no necesita clave ni cuenta
TICKETMASTER_URL = "https://app.ticketmaster.com/discovery/v2/events.json"
DEFAULT_PLAYLIST = "Mi playlist"


# ======================= helpers de Deezer (sin clave) =======================
async def _deezer(http: httpx.AsyncClient, path: str, **params) -> dict:
    try:
        resp = await http.get(f"{DEEZER_URL}/{path}", params=params)
        data = resp.json()
    except Exception as exc:  # red caída, JSON inválido...
        raise ToolError(f"No se pudo consultar Deezer: {exc}")
    if isinstance(data, dict) and "error" in data:
        err = data["error"]
        raise ToolError(f"Deezer: {err.get('message', 'error desconocido') if isinstance(err, dict) else err}")
    return data


def _track(t: dict) -> dict:
    album = t.get("album") or {}
    return {
        "title": t.get("title", ""),
        "artist": (t.get("artist") or {}).get("name", ""),
        "url": t.get("link", ""),
        "artwork": album.get("cover_medium") or album.get("cover") or "",
        "preview": t.get("preview", ""),  # mp3 de 30 s
    }


def _artist(a: dict) -> dict:
    return {"name": a.get("name", ""), "url": a.get("link", ""), "image": a.get("picture_medium") or a.get("picture") or ""}


async def _playlist_tracks(http: httpx.AsyncClient, query: str, playlists: int = 2, per_playlist: int = 40) -> list[dict]:
    """Canciones de las playlists de Deezer que mejor encajan con una palabra clave (mood, género, situación)."""
    found = await _deezer(http, "search/playlist", q=query, limit=playlists + 3)
    candidates = found.get("data", [])
    ids = [p["id"] for p in candidates if p.get("nb_tracks", 99) >= 10][:playlists] or [p["id"] for p in candidates][:playlists]
    lists = await asyncio.gather(
        *[_deezer(http, f"playlist/{i}/tracks", limit=per_playlist) for i in ids], return_exceptions=True
    )
    return [t for chunk in lists if isinstance(chunk, dict) for t in chunk.get("data", [])]


async def _find_artist(http: httpx.AsyncClient, name: str) -> dict | None:
    data = await _deezer(http, "search/artist", q=name, limit=1)
    results = data.get("data", [])
    return results[0] if results else None


async def _lookup(http: httpx.AsyncClient, title: str, artist: str) -> dict:
    """Carátula y preview de una canción concreta."""
    try:
        data = await _deezer(http, "search", q=f'artist:"{artist}" track:"{title}"', limit=1)
        if not data.get("data"):
            data = await _deezer(http, "search", q=f"{title} {artist}", limit=1)
        if data.get("data"):
            t = _track(data["data"][0])
            return {"artwork": t["artwork"], "preview": t["preview"]}
    except ToolError:
        pass
    return {"artwork": "", "preview": ""}


def _clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


# ======================= DESCUBRIR MÚSICA (Deezer) =======================
@mcp.tool
async def search_tracks_by_mood(tags: list[str], limit: int = 8) -> dict:
    """Busca canciones para un estado de ánimo, situación o género a partir de 1-3 palabras clave,
    por ejemplo ['happy', 'indie pop'], ['sad', 'acoustic'], ['road trip'], ['workout'], ['chill'], ['rock'].
    Devuelve canciones con carátula y preview de 30 s."""
    limit = _clamp(limit, 1, 15)
    tags = [t.strip() for t in tags if t.strip()][:3] or ["pop"]
    queries = list(dict.fromkeys([*tags, " ".join(tags)]))
    async with httpx.AsyncClient(timeout=15) as http:
        pools = await asyncio.gather(*[_playlist_tracks(http, q) for q in queries])
    pool, seen = [], set()
    for raw_tracks in pools:
        for raw in raw_tracks:
            item = _track(raw)
            key = (item["title"].lower(), item["artist"].lower())
            if item["title"] and key not in seen:
                seen.add(key)
                pool.append(item)
    random.shuffle(pool)
    result: dict = {"tags": tags, "tracks": pool[:limit]}
    if not pool:
        result["message"] = "No hay resultados para esas palabras clave; prueba con otras más comunes."
    return result


@mcp.tool
async def search_artists_by_tag(tag: str, limit: int = 8) -> dict:
    """Devuelve artistas populares asociados a un género, estado de ánimo o situación (por ejemplo 'indie', 'chill', 'workout')."""
    limit = _clamp(limit, 1, 15)
    async with httpx.AsyncClient(timeout=15) as http:
        raw_tracks = await _playlist_tracks(http, tag.strip())
    counts: Counter = Counter()
    info: dict[int, dict] = {}
    for t in raw_tracks:
        a = t.get("artist") or {}
        if a.get("id"):
            counts[a["id"]] += 1
            info[a["id"]] = _artist(a)
    artists = [info[i] for i, _ in counts.most_common(limit)]
    return {"tag": tag, "artists": artists}


@mcp.tool
async def get_similar_artists(artist: str, limit: int = 8) -> dict:
    """Devuelve artistas similares a un artista dado."""
    limit = _clamp(limit, 1, 15)
    async with httpx.AsyncClient(timeout=15) as http:
        found = await _find_artist(http, artist)
        if not found:
            return {"based_on": artist, "artists": [], "message": f"No se encontró al artista {artist}."}
        data = await _deezer(http, f"artist/{found['id']}/related", limit=limit)
    artists = [{**_artist(a), "fans": a.get("nb_fan")} for a in data.get("data", [])]
    result: dict = {"based_on": found.get("name", artist), "artists": artists}
    if not artists:
        result["message"] = f"No se encontraron artistas similares a {artist}."
    return result


@mcp.tool
async def get_artist_top_tracks(artist: str, limit: int = 6) -> dict:
    """Devuelve las canciones más populares de un artista (con carátula y preview de 30 s)."""
    limit = _clamp(limit, 1, 15)
    async with httpx.AsyncClient(timeout=15) as http:
        found = await _find_artist(http, artist)
        if not found:
            return {"artist": artist, "tracks": [], "message": f"No se encontró al artista {artist}."}
        data = await _deezer(http, f"artist/{found['id']}/top", limit=limit)
    return {"artist": found.get("name", artist), "tracks": [_track(t) for t in data.get("data", [])]}


@mcp.tool
async def search_track(query: str, limit: int = 5) -> dict:
    """Busca una canción concreta por título (y opcionalmente artista), por ejemplo 'Blinding Lights The Weeknd'."""
    limit = _clamp(limit, 1, 10)
    async with httpx.AsyncClient(timeout=15) as http:
        data = await _deezer(http, "search", q=query, limit=limit)
    return {"query": query, "tracks": [_track(t) for t in data.get("data", [])]}


# ======================= CONCIERTOS (Ticketmaster) =======================
@mcp.tool
async def find_concerts(
    artist: str = "",
    city: str = "",
    country_code: str = "ES",
    start_date: str = "",
    end_date: str = "",
    max_results: int = 8,
) -> dict:
    """Busca conciertos de música en Ticketmaster. Todos los filtros son opcionales:
    artist (nombre), city (ciudad), country_code (ISO de 2 letras, p. ej. ES, GB, US),
    start_date y end_date (formato YYYY-MM-DD). Si no hay resultados, devuelve found=0:
    en ese caso conviene probar sin ciudad o con otro país, y decirle la verdad al usuario."""
    if not TICKETMASTER_API_KEY:
        raise ToolError("Falta TICKETMASTER_API_KEY en el archivo .env")
    params: dict = {
        "apikey": TICKETMASTER_API_KEY,
        "classificationName": "music",
        "size": _clamp(max_results, 1, 20),
        "sort": "date,asc",
    }
    if artist:
        params["keyword"] = artist
    if city:
        params["city"] = city
    if country_code:
        params["countryCode"] = country_code.upper()
    if start_date:
        params["startDateTime"] = f"{start_date}T00:00:00Z"
    if end_date:
        params["endDateTime"] = f"{end_date}T23:59:59Z"
    try:
        async with httpx.AsyncClient(timeout=15) as http:
            resp = await http.get(TICKETMASTER_URL, params=params)
        data = resp.json()
    except Exception as exc:
        raise ToolError(f"No se pudo consultar Ticketmaster: {exc}")
    if resp.status_code != 200:
        fault = data.get("fault", {}).get("faultstring") or data.get("errors") or resp.status_code
        raise ToolError(f"Ticketmaster devolvió un error: {fault}")

    events = []
    for ev in data.get("_embedded", {}).get("events", []):
        venue = (ev.get("_embedded", {}).get("venues") or [{}])[0]
        attractions = [a.get("name", "") for a in ev.get("_embedded", {}).get("attractions", [])]
        day = ev.get("dates", {}).get("start", {}).get("localDate", "")
        price = (ev.get("priceRanges") or [{}])[0]
        images = sorted(ev.get("images", []), key=lambda i: i.get("width", 0), reverse=True)
        place = f'{venue.get("name", "")} {venue.get("city", {}).get("name", "")}'.strip()
        events.append(
            {
                "id": ev.get("id", ""),
                "name": ev.get("name", ""),
                "artists": attractions,
                "date": day,
                "time": ev.get("dates", {}).get("start", {}).get("localTime", ""),
                "days_until": storage.days_until(day) if day else None,
                "venue": venue.get("name", ""),
                "city": venue.get("city", {}).get("name", ""),
                "country": venue.get("country", {}).get("countryCode", ""),
                "price_min": price.get("min"),
                "price_max": price.get("max"),
                "currency": price.get("currency", ""),
                "url": ev.get("url", ""),
                "image": images[0]["url"] if images else "",
                "calendar_url": storage.calendar_url(ev.get("name", ""), day, place) if day else "",
            }
        )
    result: dict = {
        "filters": {k: v for k, v in params.items() if k != "apikey"},
        "found": len(events),
        "events": events,
    }
    if not events:
        result["message"] = "Ticketmaster no devolvió conciertos con esos filtros."
    return result


# ======================= PERFIL DEL USUARIO (local) =======================
@mcp.tool
def get_user_profile() -> dict:
    """Devuelve el perfil guardado del usuario (ciudad, país, géneros favoritos, presupuesto...)."""
    return storage.get_state()["profile"]


@mcp.tool
def set_user_profile(
    city: str = "",
    country_code: str = "",
    favorite_genres: list[str] | None = None,
    budget_eur: float | None = None,
    notes: str = "",
) -> dict:
    """Guarda o actualiza datos del perfil del usuario. Solo se modifican los campos que se pasen."""
    return storage.update_profile(
        city=city, country_code=country_code.upper(), favorite_genres=favorite_genres,
        budget_eur=budget_eur, notes=notes,
    )


# ======================= PLAYLIST (local) =======================
@mcp.tool
async def add_to_playlist(title: str, artist: str, playlist: str = DEFAULT_PLAYLIST) -> dict:
    """Añade una canción a una playlist del usuario (se crea si no existe)."""
    async with httpx.AsyncClient(timeout=15) as http:
        extra = await _lookup(http, title, artist)
    song = {"title": title, "artist": artist, **extra}
    added = storage.add_song(playlist, song)
    return {"added": added, "playlist": playlist, "song": song,
            "message": "Añadida." if added else "Esa canción ya estaba en la playlist."}


@mcp.tool
def remove_from_playlist(title: str, artist: str = "", playlist: str = DEFAULT_PLAYLIST) -> dict:
    """Elimina una canción de una playlist."""
    return {"removed": storage.remove_song(playlist, title, artist), "playlist": playlist}


@mcp.tool
def list_playlists() -> dict:
    """Lista todas las playlists del usuario con sus canciones."""
    return {"playlists": storage.get_state()["playlists"]}


# ======================= ARTISTAS FAVORITOS (local) =======================
@mcp.tool
def add_favorite_artist(name: str) -> dict:
    """Guarda un artista en los favoritos del usuario."""
    return {"added": storage.add_artist(name), "artist": name}


@mcp.tool
def remove_favorite_artist(name: str) -> dict:
    """Quita un artista de los favoritos del usuario."""
    return {"removed": storage.remove_artist(name), "artist": name}


@mcp.tool
def list_favorite_artists() -> dict:
    """Lista los artistas favoritos del usuario."""
    return {"favorite_artists": storage.get_state()["favorite_artists"]}


# ======================= CONCIERTOS GUARDADOS (local) =======================
@mcp.tool
def save_concert(
    event_id: str, name: str, date: str, venue: str = "", city: str = "", url: str = "",
    price_min: float | None = None, currency: str = "", image: str = "",
) -> dict:
    """Guarda un concierto en la lista de deseos. Usa los datos devueltos por find_concerts
    (id como event_id, fecha en formato YYYY-MM-DD)."""
    added = storage.save_concert(
        {"id": event_id, "name": name, "date": date, "venue": venue, "city": city, "url": url,
         "price_min": price_min, "currency": currency, "image": image}
    )
    return {"saved": added, "message": "Concierto guardado." if added else "Ese concierto ya estaba guardado."}


@mcp.tool
def list_saved_concerts() -> dict:
    """Lista los conciertos guardados por el usuario, con los días que faltan."""
    concerts = storage.get_state()["concerts"]
    for c in concerts:
        c["days_until"] = storage.days_until(c["date"]) if c.get("date") else None
    return {"concerts": concerts}


@mcp.tool
def remove_saved_concert(event_id: str) -> dict:
    """Elimina un concierto de la lista de guardados."""
    return {"removed": storage.remove_concert(event_id)}


# ======================= UTILIDADES =======================
@mcp.tool
def days_until(date: str) -> dict:
    """Calcula cuántos días faltan hasta una fecha (YYYY-MM-DD). Negativo si ya pasó."""
    try:
        return {"date": date, "days": storage.days_until(date)}
    except ValueError:
        raise ToolError("Formato de fecha inválido, usa YYYY-MM-DD")


@mcp.tool
def create_calendar_link(title: str, date: str, location: str = "", details: str = "") -> dict:
    """Genera un enlace para añadir un evento (día completo) a Google Calendar. Fecha en YYYY-MM-DD."""
    try:
        return {"calendar_url": storage.calendar_url(title, date, location, details)}
    except ValueError:
        raise ToolError("Formato de fecha inválido, usa YYYY-MM-DD")


if __name__ == "__main__":
    mcp.run(transport="http", host="127.0.0.1", port=8001)
