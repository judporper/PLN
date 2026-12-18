"""Aplicación web (FastAPI): chat + paneles de canciones, playlist, artistas y conciertos.

Arranque:  uvicorn app.main:app --reload
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import storage
from .agent import MusicAgent
from .config import OPENAI_MODEL, STATIC_DIR, keys_status

agent = MusicAgent()


@asynccontextmanager
async def lifespan(app: FastAPI):
    await agent.start()
    print(f"[MusicMate] {len(agent.tools)} herramientas MCP cargadas | claves: {keys_status()}")
    yield
    await agent.stop()


app = FastAPI(title="MusicMate", lifespan=lifespan)


class ChatIn(BaseModel):
    session_id: str
    message: str


class SongIn(BaseModel):
    title: str
    artist: str
    playlist: str = "Mi playlist"
    artwork: str = ""
    preview: str = ""


class ArtistIn(BaseModel):
    name: str


class ConcertIn(BaseModel):
    id: str
    name: str
    date: str = ""
    venue: str = ""
    city: str = ""
    url: str = ""
    price_min: float | None = None
    currency: str = ""
    image: str = ""
    calendar_url: str = ""


@app.get("/api/health")
async def health():
    return {"keys": keys_status(), "model": OPENAI_MODEL, "tools": len(agent.tools)}


@app.get("/api/tools")
async def tools():
    return [{"name": t["function"]["name"], "description": t["function"]["description"]} for t in agent.tools]


@app.get("/api/state")
async def state():
    return storage.get_state()


@app.post("/api/chat")
async def chat(body: ChatIn):
    try:
        result = await agent.chat(body.session_id, body.message)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"{type(exc).__name__}: {exc}")
    result["state"] = storage.get_state()
    return result


@app.post("/api/reset")
async def reset(body: ChatIn):
    agent.reset(body.session_id)
    return {"ok": True}


@app.post("/api/playlist")
async def add_song(song: SongIn):
    data = song.model_dump()
    playlist = data.pop("playlist")
    return {"added": storage.add_song(playlist, data), "state": storage.get_state()}


@app.delete("/api/playlist")
async def remove_song(title: str, artist: str = "", playlist: str = "Mi playlist"):
    return {"removed": storage.remove_song(playlist, title, artist), "state": storage.get_state()}


@app.post("/api/artists")
async def add_artist(artist: ArtistIn):
    return {"added": storage.add_artist(artist.name), "state": storage.get_state()}


@app.delete("/api/artists")
async def remove_artist(name: str):
    return {"removed": storage.remove_artist(name), "state": storage.get_state()}


@app.post("/api/concerts")
async def save_concert(concert: ConcertIn):
    return {"saved": storage.save_concert(concert.model_dump()), "state": storage.get_state()}


@app.delete("/api/concerts/{concert_id}")
async def remove_concert(concert_id: str):
    return {"removed": storage.remove_concert(concert_id), "state": storage.get_state()}


@app.get("/")
async def index():
    return FileResponse(STATIC_DIR / "index.html")


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
