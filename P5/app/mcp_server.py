"""Servidor MCP propio (FastMCP): herramientas de música, conciertos y datos locales.

Se puede usar de dos formas:
  * Integrado: la app lo conecta en memoria (por defecto).
  * Aparte:    python -m app.mcp_server   ->  http://127.0.0.1:8001/mcp
"""
import asyncio
import random
from typing import Any

import httpx
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

from . import storage
from .config import LASTFM_API_KEY, TICKETMASTER_API_KEY

mcp = FastMCP(
    name="MusicMate",
    instructions="Herramientas para descubrir música, buscar conciertos y gestionar la playlist, "
    "los artistas favoritos y los conciertos guardados del usuario.",
)

LASTFM_URL = "https://ws.audioscrobbler.com/2.0/"
TICKETMASTER_URL = "https://app.ticketmaster.com/discovery/v2/events.json"
ITUNES_URL = "https://itunes.apple.com/search"
DEFAULT_PLAYLIST = "Mi playlist"


# ======================= helpers de APIs externas =======================
async def _lastfm(http: httpx.AsyncClient, method: str, **params) -> dict:
    if not LASTFM_API_KEY:
        raise ToolError("Falta LASTFM_API_KEY en el archivo .env")
    try:
        resp = await http.get(
            LASTFM_URL, params={"method": method, "api_key": LASTFM_API_KEY, "format": "json", **params}
        )
        data = resp.json()
    except Exception as exc:  # red caída, JSON inválido...
        raise ToolError(f"No se pudo consultar Last.fm: {exc}")
    if "error" in data:
        raise ToolError(f"Last.fm: {data.get('message', 'error desconocido')}")
    return data


def _artist_name(raw: Any) -> str:
    return raw.get("name", "") if isinstance(raw, dict) else str(raw)


async def _itunes(http: httpx.AsyncClient, title: str, artist: str) -> dict:
    """Carátula y preview de 30 s desde la API pública de iTunes (sin clave)."""
    try:
        resp = await http.get(ITUNES_URL, params={"term": f"{title} {artist}", "entity": "song", "limit": 1})
        results = resp.json().get("results", [])
        if results:
            art = results[0].get("artworkUrl100", "").replace("100x100", "300x300")
            return {"artwork": art, "preview": results[0].get("previewUrl", "")}
    except Exception:
        pass
    return {"artwork": "", "preview": ""}


async def _enrich(http: httpx.AsyncClient, tracks: list[dict]) -> None:
    extras = await asyncio.gather(*[_itunes(http, t["title"], t["artist"]) for t in tracks])
    for track, extra in zip(tracks, extras):
        track.update(extra)


def _clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


# ======================= DESCUBRIR MÚSICA (Last.fm) =======================
@mcp.tool
async def search_tracks_by_mood(tags: list[str], limit: int = 8) -> dict:
    """Busca canciones populares a partir de etiquetas de Last.fm (en inglés), por ejemplo
    ['happy', 'indie pop'], ['sad', 'acoustic'], ['road trip'], ['workout'], ['chill'], ['rock'].
    Usa 1 a 3 etiquetas que reflejen el estado de ánimo, la situación o el género del usuario."""
    limit = _clamp(limit, 1, 15)
    async with httpx.AsyncClient(timeout=15) as http:
        responses = await asyncio.gather(
            *[_lastfm(http, "tag.gettoptracks", tag=t.lower().strip(), limit=40) for t in tags[:3]]
        )
        pool, seen = [], set()
        for data in responses:
            for t in data.get("tracks", {}).get("track", []):
                artist = _artist_name(t.get("artist"))
                key = (t["name"].lower(), artist.lower())
                if key not in seen:
                    seen.add(key)
                    pool.append({"title": t["name"], "artist": artist, "url": t.get("url", "")})
        random.shuffle(pool)
        tracks = pool[:limit]
        await _enrich(http, tracks)
    result: dict = {"tags": tags, "tracks": tracks}
    if not tracks:
        result["message"] = "No hay resultados para esas etiquetas; prueba con otras más comunes."
    return result


@mcp.tool
async def search_artists_by_tag(tag: str, limit: int = 8) -> dict:
    """Devuelve artistas populares de una etiqueta/género/estado de ánimo de Last.fm (en inglés)."""
    limit = _clamp(limit, 1, 15)
    async with httpx.AsyncClient(timeout=15) as http:
        data = await _lastfm(http, "tag.gettopartists", tag=tag.lower().strip(), limit=limit)
    artists = [
        {"name": a["name"], "url": a.get("url", "")} for a in data.get("topartists", {}).get("artist", [])
    ]
    return {"tag": tag, "artists": artists}


@mcp.tool
async def get_similar_artists(artist: str, limit: int = 8) -> dict:
    """Devuelve artistas similares a un artista dado, con un porcentaje de similitud."""
    limit = _clamp(limit, 1, 15)
    async with httpx.AsyncClient(timeout=15) as http:
        data = await _lastfm(http, "artist.getsimilar", artist=artist, limit=limit, autocorrect=1)
    artists = [
        {"name": a["name"], "match": round(float(a.get("match", 0)) * 100), "url": a.get("url", "")}
        for a in data.get("similarartists", {}).get("artist", [])
    ]
    result: dict = {"based_on": artist, "artists": artists}
    if not artists:
        result["message"] = f"No se encontraron artistas similares a {artist}."
    return result


@mcp.tool
async def get_artist_top_tracks(artist: str, limit: int = 6) -> dict:
    """Devuelve las canciones más populares de un artista (con carátula y preview de 30 s si existen)."""
    limit = _clamp(limit, 1, 15)
    async with httpx.AsyncClient(timeout=15) as http:
        data = await _lastfm(http, "artist.gettoptracks", artist=artist, limit=limit, autocorrect=1)
        tracks = [
            {"title": t["name"], "artist": _artist_name(t.get("artist")) or artist, "url": t.get("url", "")}
            for t in data.get("toptracks", {}).get("track", [])
        ]
        await _enrich(http, tracks)
    return {"artist": artist, "tracks": tracks}


@mcp.tool
async def search_track(query: str, limit: int = 5) -> dict:
    """Busca una canción concreta por título (y opcionalmente artista), por ejemplo 'Blinding Lights The Weeknd'."""
    limit = _clamp(limit, 1, 10)
    async with httpx.AsyncClient(timeout=15) as http:
        data = await _lastfm(http, "track.search", track=query, limit=limit)
        matches = data.get("results", {}).get("trackmatches", {}).get("track", [])
        tracks = [
            {"title": t["name"], "artist": _artist_name(t.get("artist")), "url": t.get("url", "")}
            for t in matches
        ]
        await _enrich(http, tracks)
    return {"query": query, "tracks": tracks}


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
        extra = await _itunes(http, title, artist)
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
