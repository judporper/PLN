"""Agente: bucle de razonamiento con LM Studio (local), Groq (nube gratis) u OpenAI + cliente MCP de FastMCP."""
import json
import time
from datetime import date

from fastmcp import Client
from openai import AsyncOpenAI, BadRequestError, RateLimitError

from .config import API_KEY, BASE_URL, DEFAULT_CITY, DEFAULT_COUNTRY, LOCAL, MCP_URL, MODEL, PROVIDER
from .mcp_server import mcp

MAX_STEPS = 8        # máximo de rondas modelo -> herramientas por mensaje
MAX_HISTORY = 40     # mensajes que se conservan por sesión
# Los modelos locales tienen poco contexto y los planes gratuitos limitan los tokens por minuto:
# al modelo solo se le devuelve una versión compacta de cada resultado (la web recibe el completo).
MAX_TOOL_CHARS = 3500 if LOCAL else 5000
DROP_KEYS = {"image", "artwork", "preview", "filters"}


def system_prompt() -> str:
    return f"""Eres MusicMate, un agente que recomienda música según los gustos, vivencias y situaciones de la persona, y la conecta con conciertos.
Hoy es {date.today():%Y-%m-%d}. Ciudad por defecto: {DEFAULT_CITY} ({DEFAULT_COUNTRY}).

Cómo trabajar:
- Si la persona cuenta cómo se siente o qué le pasa, tradúcelo a 1-3 etiquetas musicales en inglés (happy, sad, chill, road trip, workout, indie pop...) y usa search_tracks_by_mood. Si menciona un artista, usa get_similar_artists o get_artist_top_tracks.
- Para conciertos, consulta primero get_user_profile para conocer su ciudad y país. Si falta la ciudad, pregúntala o usa la ciudad por defecto.
- Si find_concerts no devuelve nada en su ciudad, prueba una vez en todo el país o con otro país cercano y explícaselo con honestidad. Nunca inventes conciertos, fechas, precios ni canciones: solo habla de lo que devuelvan las herramientas.
- Guarda canciones, artistas o conciertos solo cuando la persona lo pida o lo acepte. Si menciona su ciudad, presupuesto o géneros favoritos, guárdalos con set_user_profile.
- Puedes combinar varias herramientas en una misma respuesta (por ejemplo: canciones -> artista -> conciertos -> enlace de calendario).
- Responde en el idioma de la persona, en texto plano (sin markdown), breve y cercano. Las tarjetas con canciones, artistas y conciertos ya se muestran en la web, así que no repitas listas largas: comenta lo más relevante y propone un siguiente paso.
- Cuando el usuario solicite añadir un concierto al calendario, utiliza create_calendar_link.
- Utiliza exclusivamente la URL devuelta en calendar_url para Google Calendar.
- Nunca confundas los enlaces de compra de entradas con los de Google Calendar.
- El usuario debe confirmar el evento en Google Calendar. No afirmes que ya está guardado."""

def _result_text(result) -> str:
    return "\n".join(block.text for block in result.content if hasattr(block, "text"))


def _slim(data):
    """Versión reducida del resultado de una herramienta para el modelo (sin URLs de imágenes, etc.)."""
    if isinstance(data, dict):
        keep_url = "venue" in data  # en los conciertos la url sí hace falta para poder guardarlos
        return {k: _slim(v) for k, v in data.items() if k not in DROP_KEYS and (k != "url" or keep_url)}
    if isinstance(data, list):
        return [_slim(v) for v in data]
    return data


class MusicAgent:
    def __init__(self) -> None:
        self.model = MODEL
        self.openai = AsyncOpenAI(
            api_key=API_KEY, base_url=BASE_URL,
            timeout=180, max_retries=0 if LOCAL else 2
        ) if API_KEY else None
        self.mcp_client = Client(MCP_URL) if MCP_URL else Client(mcp)  # URL remota o en memoria
        self.tools: list[dict] = []
        self.sessions: dict[str, list[dict]] = {}

    async def start(self) -> None:
        await self.mcp_client.__aenter__()
        listed = await self.mcp_client.list_tools()
        self.tools = [
            {
                "type": "function",
                "function": {"name": t.name, "description": t.description or "", "parameters": getattr(t, "input_schema", None) or t.inputSchema},
            }
            for t in listed
        ]

    async def stop(self) -> None:
        await self.mcp_client.__aexit__(None, None, None)
        if self.openai:
            await self.openai.close()

    def reset(self, session_id: str) -> None:
        self.sessions.pop(session_id, None)

    def _history(self, session_id: str) -> list[dict]:
        history = self.sessions.setdefault(session_id, [{"role": "system", "content": system_prompt()}])
        history[0] = {"role": "system", "content": system_prompt()}
        while len(history) > MAX_HISTORY:   # recorta por turnos completos
            del history[1]
            while len(history) > 1 and history[1]["role"] != "user":
                del history[1]
        # los resultados de herramientas de turnos anteriores se acortan para ahorrar contexto
        last_user = max((i for i, m in enumerate(history) if m["role"] == "user"), default=0)
        for m in history[:last_user]:
            if m["role"] == "tool" and len(m["content"]) > 300:
                m["content"] = m["content"][:300] + "…(resultado anterior recortado)"
        return history

    async def call_tool(self, name: str, args: dict):
        """Ejecuta una herramienta MCP. Devuelve (texto_compacto_para_el_modelo, dato_completo_para_la_web)."""
        try:
            result = await self.mcp_client.call_tool(name, args)
            text = _result_text(result)
        except Exception as exc:
            text = json.dumps({"error": str(exc)}, ensure_ascii=False)
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            return text[:MAX_TOOL_CHARS], text
        return json.dumps(_slim(parsed), ensure_ascii=False)[:MAX_TOOL_CHARS], parsed

    async def _complete(self, history: list[dict]):
        """Llama al modelo con mensajes de error claros y reintento si la llamada a herramienta sale mal formada."""
        last_error = None
        for _ in range(3):
            try:
                return await self.openai.chat.completions.create(
                    model=self.model, messages=history, tools=self.tools, tool_choice="auto"
                )
            except RateLimitError:
                raise RuntimeError(f"Has alcanzado el límite gratuito de {PROVIDER}. Espera un minuto y vuelve a intentarlo.")
            except BadRequestError as exc:
                text = str(exc).lower()
                if "context" in text and ("length" in text or "overflow" in text or "exceed" in text):
                    raise RuntimeError(
                        "El contexto del modelo se ha quedado pequeño. En LM Studio sube 'Context Length' "
                        "a 8192 o más al cargar el modelo, o pulsa ↺ para empezar una conversación nueva."
                    ) from exc
                if "tool_use_failed" in text or "failed to call a function" in text or "tool call" in text:
                    last_error = exc
                    continue
                raise
        raise RuntimeError(f"El modelo generó una llamada a herramienta inválida varias veces: {last_error}")

    async def chat(self, session_id: str, user_text: str) -> dict:
        if self.openai is None:
            raise RuntimeError("Falta la clave del proveedor en el archivo .env (GROQ_API_KEY u OPENAI_API_KEY)")
        if not self.model and LOCAL:
            try:
                models = await self.openai.models.list(timeout=10)
            except Exception as exc:
                raise RuntimeError("Comprueba LM Studio, el servidor local en el puerto 1234 y el token si activaste autenticación.") from exc
            self.model = next((m.id for m in models.data if "embed" not in m.id.lower()), "")
            if not self.model:
                raise RuntimeError("Carga un modelo de chat con soporte de herramientas en LM Studio.")
        history = self._history(session_id).copy()
        history.append({"role": "user", "content": user_text})
        trace: list[dict] = []
        reply = ""

        for step in range(1, MAX_STEPS + 1):
            started = time.perf_counter()
            response = await self._complete(history)
            choice = response.choices[0]
            message = choice.message
            trace.append({
                "type": "model_call", "step": step, "model": f"{PROVIDER}/{self.model}", "messages_sent": len(history),
                "finish_reason": choice.finish_reason, "ms": round((time.perf_counter() - started) * 1000),
            })
            history.append(message.model_dump(exclude_none=True))

            if not message.tool_calls:
                reply = message.content or ""
                break

            for call in message.tool_calls:
                try:
                    args = json.loads(call.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = {}
                started = time.perf_counter()
                text_for_model, parsed = await self.call_tool(call.function.name, args)
                trace.append({
                    "type": "tool_call", "name": call.function.name, "args": args, "result": parsed,
                    "ms": round((time.perf_counter() - started) * 1000),
                })
                history.append({"role": "tool", "tool_call_id": call.id, "content": text_for_model})
        else:
            reply = "Me he liado con demasiados pasos. ¿Puedes reformular lo que necesitas?"
            history.append({"role": "assistant", "content": reply})

        self.sessions[session_id] = history
        return {"reply": reply, "trace": trace}
