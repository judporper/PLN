# MusicMate – agente musical con FastMCP + OpenAI

Agente conversacional (OpenAI, tool calling) que recomienda canciones y artistas según cómo te sientes o qué vives, busca conciertos y guarda tu playlist, artistas favoritos y conciertos. Las herramientas están en un servidor MCP propio hecho con FastMCP.

## Estructura
- `app/mcp_server.py` – servidor FastMCP (19 herramientas: Last.fm, iTunes, Ticketmaster, JSON local, Calendar)
- `app/agent.py` – bucle del agente: modelo de OpenAI + cliente MCP
- `app/main.py` – web FastAPI (chat + paneles)
- `app/storage.py` – persistencia en `data/db.json`
- `static/` – interfaz web
- `cli.py` – versión por terminal
- `notebooks/demo_musicmate.ipynb` – demo paso a paso

## Instalación
```
python -m venv .venv
.venv\Scripts\activate        # Windows  (Linux/Mac: source .venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env        # Linux/Mac: cp .env.example .env
```
Rellena las claves en `.env`.

## Ejecución
```
uvicorn app.main:app --reload     # web en http://127.0.0.1:8000
python cli.py                     # alternativa por terminal
```
Opcional: MCP como servicio aparte: `python -m app.mcp_server` y `MCP_URL=http://127.0.0.1:8001/mcp` en `.env`.
