const $ = (s) => document.querySelector(s);
const sessionId = localStorage.getItem("mm_session") || (crypto.randomUUID?.() ?? String(Date.now()));
localStorage.setItem("mm_session", sessionId);

let state = { playlists: {}, favorite_artists: [], concerts: [], profile: {} };
let found = { tracks: [], artists: [], events: [] };
let traceLog = [];

const SUGGESTIONS = [
  "Acabo de aprobar un examen difícil y quiero celebrarlo",
  "Voy a hacer un viaje largo en coche, ¿qué escucho?",
  "Estoy de bajón y necesito algo que me anime",
  "Me flipa Rosalía, ¿qué más me recomiendas y hay conciertos?",
];

// ---------- utilidades DOM ----------
function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v);
  }
  for (const c of children.flat()) if (c != null) node.append(c);
  return node;
}
const btn = (label, fn) => el("button", { type: "button", onclick: fn }, label);
const link = (label, href) => el("a", { href, target: "_blank", rel: "noopener" }, label);

async function api(path, options = {}) {
  const res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...options });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || `Error ${res.status}`);
  return data;
}

// ---------- chat ----------
function addMsg(text, cls) {
  const m = el("div", { class: `msg ${cls}` });

  if (cls === "bot") {
    const formato = /\*\*(.+?)\*\*|\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)|(https?:\/\/[^\s]+)/g;
    let inicio = 0;

    for (const match of text.matchAll(formato)) {
      m.append(text.slice(inicio, match.index));

      if (match[1]) {
        m.append(el("strong", {}, match[1]));
      } else {
        const url = match[3] || match[4];
        m.append(link(match[2] || "Abrir enlace", url));
      }

      inicio = match.index + match[0].length;
    }

    m.append(text.slice(inicio));
  } else {
    m.append(text);
  }

  $("#messages").append(m);
  $("#messages").scrollTop = $("#messages").scrollHeight;
  return m;
}

async function send(text) {
  if (!text.trim()) return;
  addMsg(text, "user");
  $("#input").value = "";
  $("#send").disabled = true;
  const thinking = addMsg("Pensando…", "tools");
  try {
    const out = await api("/api/chat", { method: "POST", body: JSON.stringify({ session_id: sessionId, message: text }) });
    thinking.remove();
    const used = out.trace.filter((t) => t.type === "tool_call").map((t) => t.name);
    if (used.length) addMsg("🔧 " + used.join(" → "), "tools");
    addMsg(out.reply, "bot");
    state = out.state;
    collect(out.trace);
    traceLog = [...out.trace.map((t) => ({ ...t, question: text })), ...traceLog];
    renderAll();
  } catch (e) {
    thinking.remove();
    addMsg("⚠ " + e.message, "err");
  } finally {
    $("#send").disabled = false;
    $("#input").focus();
  }
}

function collect(trace) {
  for (const t of trace) {
    if (t.type !== "tool_call" || typeof t.result !== "object" || !t.result) continue;
    if (Array.isArray(t.result.tracks) && t.result.tracks.length) found.tracks = t.result.tracks;
    if (Array.isArray(t.result.artists) && t.result.artists.length) found.artists = t.result.artists;
    if (Array.isArray(t.result.events) && t.result.events.length) found.events = t.result.events;
  }
}

// ---------- acciones sobre el estado ----------
async function mutate(path, method, body) {
  try {
    const out = await api(path, { method, body: body ? JSON.stringify(body) : undefined });
    state = out.state;
    renderAll();
  } catch (e) { addMsg("⚠ " + e.message, "err"); }
}
const q = encodeURIComponent;
const addSong = (t) => mutate("/api/playlist", "POST", { title: t.title, artist: t.artist, artwork: t.artwork || "", preview: t.preview || "" });
const removeSong = (t, pl) => mutate(`/api/playlist?title=${q(t.title)}&artist=${q(t.artist)}&playlist=${q(pl)}`, "DELETE");
const addArtist = (name) => mutate("/api/artists", "POST", { name });
const removeArtist = (name) => mutate(`/api/artists?name=${q(name)}`, "DELETE");
const saveConcert = (e) => mutate("/api/concerts", "POST", {
  id: e.id, name: e.name, date: e.date, venue: e.venue, city: e.city, url: e.url,
  price_min: e.price_min, currency: e.currency || "", image: e.image || "", calendar_url: e.calendar_url || "",
});
const removeConcert = (id) => mutate(`/api/concerts/${q(id)}`, "DELETE");

const player = $("#player");
function play(url, button) {
  if (!url) return;
  if (!player.paused && player.src === url) { player.pause(); button.textContent = "▶ Preview"; return; }
  player.src = url; player.play(); button.textContent = "⏸ Pausa";
  player.onended = () => (button.textContent = "▶ Preview");
}

// ---------- tarjetas ----------
const cover = (src, fallback = "♪") => src ? el("img", { src, alt: "", loading: "lazy" }) : el("div", { class: "ph" }, fallback);
const inPlaylist = (t) => Object.values(state.playlists).flat().some((s) => s.title.toLowerCase() === t.title.toLowerCase() && s.artist.toLowerCase() === t.artist.toLowerCase());
const isFav = (name) => state.favorite_artists.some((a) => a.name.toLowerCase() === name.toLowerCase());
const isSaved = (id) => state.concerts.some((c) => c.id === id);

function trackCard(t) {
  const prev = t.preview ? btn("▶ Preview", (ev) => play(t.preview, ev.target)) : null;
  const add = inPlaylist(t) ? el("span", { class: "badge" }, "✓ En playlist") : btn("+ Playlist", () => addSong(t));
  return el("div", { class: "card" }, cover(t.artwork),
    el("div", { class: "body" }, el("div", { class: "t" }, t.title), el("div", { class: "s" }, t.artist),
      el("div", { class: "actions" }, prev, add, t.url ? link("Deezer", t.url) : null)));
}
function artistCard(a) {
  const fav = isFav(a.name) ? el("span", { class: "badge" }, "★ Favorito") : btn("☆ Favorito", () => addArtist(a.name));
  return el("div", { class: "card" }, cover(a.image, a.name[0]?.toUpperCase() || "♪"),
    el("div", { class: "body" }, el("div", { class: "t" }, a.name),
      a.match != null ? el("div", { class: "s" }, `${a.match}% similar`) : null,
      el("div", { class: "actions" }, fav, btn("Conciertos", () => send(`¿Hay conciertos de ${a.name}?`)),
        a.url ? link("Deezer", a.url) : null)));
}
function concertCard(e) {
  const price = e.price_min != null ? `desde ${e.price_min} ${e.currency || ""}` : "precio no indicado";
  const when = e.date ? `${e.date}${e.time ? " · " + e.time.slice(0, 5) : ""}${e.days_until != null ? ` (en ${e.days_until} días)` : ""}` : "";
  const save = isSaved(e.id) ? el("span", { class: "badge" }, "✓ Guardado") : btn("Guardar", () => saveConcert(e));
  return el("div", { class: "card" }, cover(e.image, "🎤"),
    el("div", { class: "body" }, el("div", { class: "t" }, e.name),
      el("div", { class: "s" }, when), el("div", { class: "s" }, `${e.venue}${e.city ? ", " + e.city : ""}`),
      el("div", { class: "s" }, price),
      el("div", { class: "actions" }, save, e.calendar_url ? link("📅 Calendar", e.calendar_url) : null,
        e.url ? link("Entradas", e.url) : null)));
}

// ---------- paneles ----------
const section = (title, items, mk, cls = "grid") => items.length
  ? [el("h3", {}, title), el("div", { class: cls }, items.map(mk))] : [];

function renderDiscover() {
  const box = $("#tab-discover"); box.replaceChildren();
  const parts = [...section("Canciones", found.tracks, trackCard), ...section("Artistas", found.artists, artistCard),
    ...section("Conciertos", found.events, concertCard)];
  box.append(...(parts.length ? parts : [el("div", { class: "empty" }, "Aquí aparecerán las canciones, artistas y conciertos que encuentre el agente. Empieza hablando con él.")]));
}
function renderPlaylist() {
  const box = $("#tab-playlist"); box.replaceChildren();
  const names = Object.keys(state.playlists).filter((n) => state.playlists[n].length);
  if (!names.length) return box.append(el("div", { class: "empty" }, "Tu playlist está vacía."));
  for (const name of names) {
    box.append(el("h3", {}, `${name} (${state.playlists[name].length})`));
    for (const s of state.playlists[name]) {
      box.append(el("div", { class: "row" }, cover(s.artwork), el("div", { class: "info" },
        el("div", { class: "t" }, s.title), el("div", { class: "s" }, s.artist)),
        s.preview ? btn("▶", (ev) => play(s.preview, ev.target)) : null, btn("✕", () => removeSong(s, name))));
    }
  }
}
function renderArtists() {
  const box = $("#tab-artists"); box.replaceChildren();
  if (!state.favorite_artists.length) return box.append(el("div", { class: "empty" }, "Aún no tienes artistas favoritos."));
  box.append(el("h3", {}, "Tus artistas favoritos"));
  for (const a of state.favorite_artists) {
    box.append(el("div", { class: "row" }, el("div", { class: "info" }, el("div", { class: "t" }, a.name)),
      btn("Similares", () => send(`Recomiéndame artistas parecidos a ${a.name}`)),
      btn("Conciertos", () => send(`¿Hay conciertos de ${a.name}?`)), btn("✕", () => removeArtist(a.name))));
  }
}
function renderConcerts() {
  const box = $("#tab-concerts"); box.replaceChildren();
  if (!state.concerts.length) return box.append(el("div", { class: "empty" }, "No has guardado ningún concierto."));
  box.append(el("h3", {}, "Conciertos guardados"));
  for (const c of state.concerts) {
    box.append(el("div", { class: "row" }, cover(c.image, "🎤"), el("div", { class: "info" },
      el("div", { class: "t" }, c.name), el("div", { class: "s" }, `${c.date} · ${c.venue}${c.city ? ", " + c.city : ""}`)),
      c.calendar_url ? link("📅", c.calendar_url) : null, btn("✕", () => removeConcert(c.id))));
  }
}
function renderTrace() {
  const box = $("#tab-trace"); box.replaceChildren();
  if (!traceLog.length) return box.append(el("div", { class: "empty" }, "Aquí verás cada petición al modelo y cada llamada a herramientas MCP."));
  for (const t of traceLog) {
    if (t.type === "model_call") {
      box.append(el("div", { class: "trace-item" }, el("b", {}, `Modelo ${t.model}`),
        ` · paso ${t.step} · ${t.messages_sent} mensajes enviados · ${t.finish_reason} · ${t.ms} ms`));
    } else {
      const res = typeof t.result === "string" ? t.result : JSON.stringify(t.result, null, 1);
      box.append(el("div", { class: "trace-item" }, el("b", {}, `Tool ${t.name}`), ` · ${t.ms} ms`,
        el("pre", {}, "args: " + JSON.stringify(t.args)), el("pre", {}, res.slice(0, 1500))));
    }
  }
}
function renderAll() { renderDiscover(); renderPlaylist(); renderArtists(); renderConcerts(); renderTrace(); }

// ---------- arranque ----------
document.querySelectorAll("#tabs button").forEach((b) => b.addEventListener("click", () => {
  document.querySelectorAll("#tabs button").forEach((x) => x.classList.toggle("active", x === b));
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("hidden", t.id !== "tab-" + b.dataset.tab));
}));
$("#form").addEventListener("submit", (e) => { e.preventDefault(); send($("#input").value); });
$("#reset").addEventListener("click", async () => {
  await api("/api/reset", { method: "POST", body: JSON.stringify({ session_id: sessionId, message: "" }) });
  $("#messages").replaceChildren(); traceLog = []; found = { tracks: [], artists: [], events: [] };
  addMsg("Conversación reiniciada. Tu playlist, favoritos y conciertos guardados se mantienen.", "tools");
  renderAll();
});
SUGGESTIONS.forEach((s) => $("#chips").append(el("button", { class: "chip", type: "button", onclick: () => send(s) }, s)));

(async function init() {
  addMsg("¡Hola! Cuéntame cómo te sientes, qué estás viviendo o qué te gusta escuchar y te busco canciones, artistas y conciertos.", "bot");
  try {
    const h = await api("/api/health");
    $("#status").textContent = `${h.model} · ${h.tools} herramientas MCP`;
    const missing = Object.entries(h.keys).filter(([, ok]) => !ok).map(([k]) => k);
    if (missing.length) { $("#banner").textContent = "Servicios sin configurar en .env: " + missing.join(", "); $("#banner").classList.remove("hidden"); }
    state = await api("/api/state");
  } catch (e) { addMsg("⚠ " + e.message, "err"); }
  renderAll();
})();
