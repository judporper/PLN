# MusicMate con LM Studio y FastMCP

## Coste: todo gratis
| Pieza | Coste | Clave |
|---|---|---|
| LLM: LM Studio (local) | 0 € | ninguna |
| LLM alternativo: Groq (nube) | 0 €, sin tarjeta | GROQ_API_KEY |
| Deezer (canciones, artistas, carátulas y previews de 30 s) | 0 € | ninguna |
| Ticketmaster Discovery | 0 € | TICKETMASTER_API_KEY |
| Enlaces de Google Calendar | 0 € | ninguna |

Lo único de pago sería `LLM_PROVIDER=openai`, que no hace falta.

## Si tu PC no aguanta el modelo local: Groq
1. Crea una cuenta en https://console.groq.com y en **API Keys** pulsa **Create API Key** (empieza por `gsk_`).
2. Copia `.env.example` como `.env` y pon `LLM_PROVIDER=groq` y `GROQ_API_KEY=gsk_...`.
3. Reinicia la app.

## Inicio en Windows

1. Instala LM Studio desde https://lmstudio.ai/ y descarga un modelo de chat compatible con llamadas a herramientas, por ejemplo Qwen3 8B en versión cuantizada si tu equipo tiene memoria suficiente.
2. Carga el modelo y en Developer inicia el servidor local en el puerto 1234. En LM Studio, al cargar el modelo, sube **Context Length** a 8192 o más (con el valor por defecto se queda corto con 19 herramientas). Si tienes varios modelos, copia .env.example como .env y pon el identificador exacto en LOCAL_MODEL. Si activaste autenticación, rellena LMSTUDIO_TOKEN.
3. Descomprime el ZIP. Abre PowerShell en la carpeta que contiene este README. Con Python 3.11 o 3.12 ejecuta

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app
```

Abre http://127.0.0.1:8000 y pide «Guarda a Rosalía como favorita y consulta mis artistas favoritos». Comprueba las llamadas en la pestaña de trazas. Los datos se guardan en data/db.json y se comparten entre sesiones. Para usar la terminal o el notebook, elige uno de estos comandos desde la misma carpeta.

```powershell
.\.venv\Scripts\python.exe cli.py
.\.venv\Scripts\python.exe -m jupyter notebook notebooks/demo_musicmate.ipynb
```

## Qué necesita conexión

El chat usa el SDK openai como cliente del servidor local. En modo lmstudio no usa la clave de OpenAI ni cambia a un servicio de pago si falla. El modelo se descarga por separado. El agente descubre 19 herramientas mediante FastMCP y devuelve al modelo los resultados de cada ronda. Si el modelo responde sin llamar a herramientas, revisa su compatibilidad con tool calling y el espacio disponible en el contexto.

La música se obtiene de Deezer, que no necesita clave. Para buscar conciertos configura TICKETMASTER_API_KEY en .env y reinicia la aplicación tras editarlo. Las búsquedas envían consultas a Deezer y a Ticketmaster. Calendar genera enlaces. No publiques .env.

## Práctica

El enunciado especifica la API de OpenAI. Confirma con el profesorado si acepta LM Studio. Para usar voluntariamente la API de pago cambia LLM_PROVIDER a openai y configura OPENAI_API_KEY. El servidor MCP funciona en memoria salvo que especifiques MCP_URL.
