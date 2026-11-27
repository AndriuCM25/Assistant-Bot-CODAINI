/* ===== Menú móvil ===== */
const navToggle = document.getElementById("navToggle");
const navLinks = document.getElementById("navLinks");
navToggle.addEventListener("click", () => {
  const open = navLinks.classList.toggle("open");
  navToggle.setAttribute("aria-expanded", open);
});
navLinks.addEventListener("click", e => { if (e.target.closest("a")) navLinks.classList.remove("open"); });

/* ===== Configuración de agentes ===== */
const API_BASE = ""; // vacío = mismo servidor Flask
const AGENTS = {
  agente1: {
    welcome: "¡Hola! Soy el Asistente Comercial de CODAINI. Puedo ayudarte con servicios, tarifas referenciales y plazos. ¿Qué necesitas?",
    suggestions: [
      "¿Cuánto cuesta una landing page básica y cuánto demora?",
      "¿Cuánto cuesta una capacitación in-house para 25 personas?",
      "¿Qué incluye el Plan de Soporte Avanzado?",
      "¿Cuánto dura y cuesta el curso de Introducción a la IA?"
    ]
  },
  agente2: {
    welcome: "¡Hola! Soy el Asistente de Soporte Técnico de CODAINI. Cuéntame qué incidencia tienes y te guío paso a paso.",
    suggestions: [
      "La página PHP muestra error de conexión con MySQL, ¿qué reviso?",
      "Un usuario no accede a una carpeta compartida del servidor",
      "¿Cómo respaldo una base de datos MySQL antes de actualizar?",
      "¿Cuándo escalo una incidencia a Nivel 2?"
    ]
  }
};

const $ = id => document.getElementById(id);
const chatbox = $("chatbox"), fab = $("fab"), messagesEl = $("messages"), suggestionsEl = $("suggestions");
const form = $("chatForm"), input = $("message"), sendBtn = $("sendBtn");
const tabs = document.querySelectorAll(".tab");

let current = "agente1";
const history = { agente1: [], agente2: [] };       // vista por agente
const lastResponse = { agente1: null, agente2: null }; // para continuar la conversación

/* ===== Render seguro de texto ===== */
const escapeHtml = s => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
const inline = s => escapeHtml(s)
  .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
  .replace(/`([^`]+)`/g, "<code>$1</code>");

function renderText(text) {
  const clean = text.replace(/【[^】]*】/g, "");
  let html = "", list = null;
  const close = () => { if (list) { html += `</${list}>`; list = null; } };
  for (const raw of clean.split("\n")) {
    const line = raw.trimEnd();
    let m;
    if ((m = line.match(/^\s*\d+[.)]\s+(.*)/))) {
      if (list !== "ol") { close(); html += "<ol>"; list = "ol"; }
      html += `<li>${inline(m[1])}</li>`;
    } else if ((m = line.match(/^\s*[-*•]\s+(.*)/))) {
      if (list !== "ul") { close(); html += "<ul>"; list = "ul"; }
      html += `<li>${inline(m[1])}</li>`;
    } else if (!line.trim()) { close(); }
    else { close(); html += `<p>${inline(line.replace(/^#+\s*/, ""))}</p>`; }
  }
  close();
  return html;
}

/* Texto limpio para que el avatar lo pronuncie */
function speakable(text) {
  let t = text
    .replace(/【[^】]*】/g, "")
    .replace(/```[\s\S]*?```/g, " ")
    .replace(/[*_`#>]/g, "")
    .replace(/^\s*[-•]\s+/gm, "")
    .replace(/S\/\s?([\d.,]+)/g, "$1 soles")
    .replace(/\n+/g, ". ")
    .replace(/\s+/g, " ")
    .trim();
  if (t.length > 700) {                         // respuestas largas: solo el inicio
    t = t.slice(0, 700);
    const cut = Math.max(t.lastIndexOf(". "), t.lastIndexOf("? "), t.lastIndexOf("! "));
    t = (cut > 200 ? t.slice(0, cut + 1) : t) + " El detalle completo está en el chat.";
  }
  return t;
}

/* ===== Mensajes ===== */
function addMessage(text, type, save = true) {
  const item = document.createElement("div");
  item.className = `message ${type}`;
  if (type === "bot") item.innerHTML = renderText(text); else item.textContent = text;
  messagesEl.appendChild(item);
  messagesEl.scrollTop = messagesEl.scrollHeight;
  if (save) history[current].push({ text, type });
}
function showTyping() {
  const item = document.createElement("div");
  item.className = "message bot typing"; item.id = "typing";
  item.innerHTML = "<span></span><span></span><span></span>";
  messagesEl.appendChild(item); messagesEl.scrollTop = messagesEl.scrollHeight;
}
const hideTyping = () => { const t = $("typing"); if (t) t.remove(); };

function renderAgent() {
  messagesEl.replaceChildren();
  if (history[current].length === 0) history[current].push({ text: AGENTS[current].welcome, type: "bot" });
  history[current].forEach(m => addMessage(m.text, m.type, false));
  suggestionsEl.replaceChildren();
  AGENTS[current].suggestions.forEach(q => {
    const chip = document.createElement("button");
    chip.type = "button"; chip.className = "chip"; chip.textContent = q;
    chip.addEventListener("click", () => send(q));
    suggestionsEl.appendChild(chip);
  });
}

function setAgent(key) {
  if (key === current && messagesEl.childElementCount) return;
  current = key;
  tabs.forEach(t => t.classList.toggle("active", t.dataset.agent === key));
  Avatar.stop();
  renderAgent();
}

/* Con el avatar activo, el chat se acopla a la derecha y la página se recorre a la izquierda */
function syncDock() {
  const on = !chatbox.hidden && Avatar.enabled;
  chatbox.classList.toggle("docked", on);
  document.body.classList.toggle("avatar-on", on);
}
function openChat(key) {
  chatbox.hidden = false; fab.hidden = true;
  setAgent(key || current);
  syncDock();
  input.focus();
}
function closeChat() { Avatar.stop(); chatbox.hidden = true; fab.hidden = false; syncDock(); }

fab.addEventListener("click", () => openChat());
$("closeChat").addEventListener("click", closeChat);
document.querySelectorAll("[data-open-chat]").forEach(b => b.addEventListener("click", () => openChat(b.dataset.openChat)));
tabs.forEach(t => t.addEventListener("click", () => { setAgent(t.dataset.agent); input.focus(); }));
$("resetBtn").addEventListener("click", () => { history[current] = []; lastResponse[current] = null; Avatar.stop(); renderAgent(); input.focus(); });

/* ===== Envío ===== */
async function send(message) {
  const text = message.trim();
  if (!text) return;
  const agentAtSend = current;
  addMessage(text, "user");
  input.value = ""; sendBtn.disabled = true; showTyping();
  Avatar.stop();
  try {
    const res = await fetch(`${API_BASE}/api/chat`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ agent: agentAtSend, message: text, previous_response_id: lastResponse[agentAtSend] })
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Error del servidor");
    lastResponse[agentAtSend] = data.response_id || null;
    hideTyping();
    if (agentAtSend === current) { addMessage(data.reply, "bot"); Avatar.speak(speakable(data.reply)); }
    else history[agentAtSend].push({ text: data.reply, type: "bot" });
  } catch (err) {
    hideTyping();
    addMessage(`⚠️ ${err.message === "Failed to fetch" ? "No hay conexión con el servidor. Verifica que la aplicación esté en ejecución." : err.message}`, "error", false);
  } finally { sendBtn.disabled = false; input.focus(); }
}
form.addEventListener("submit", e => { e.preventDefault(); send(input.value); });

/* ===================================================================
   AVATAR (Azure AI Speech – Text to Speech Avatar, tiempo real)
   El navegador pide token + ICE a /api/avatar/config; la clave nunca sale del backend.
   =================================================================== */
const Avatar = {
  synth: null, pc: null, ready: false, starting: null, enabled: false, muted: false,
  pane: $("avatarPane"), stage: $("avatarStage"), status: $("avatarStatus"),
  btn: $("avatarBtn"), muteBtn: $("muteBtn"), stopBtn: $("stopBtn"),

  setStatus(msg) { this.status.textContent = msg; this.status.hidden = !msg; },

  async start() {
    if (this.ready) return;
    if (this.starting) return this.starting;
    this.starting = (async () => {
      if (typeof SpeechSDK === "undefined") throw new Error("No se cargó el SDK de Speech (revisa tu conexión).");
      this.setStatus("Conectando avatar…");
      const res = await fetch(`${API_BASE}/api/avatar/config`);
      const cfg = await res.json();
      if (!res.ok) throw new Error(cfg.error || "Avatar no disponible");

      const speechConfig = SpeechSDK.SpeechConfig.fromAuthorizationToken(cfg.token, cfg.region);
      speechConfig.speechSynthesisVoiceName = cfg.voice;
      const avatarConfig = new SpeechSDK.AvatarConfig(cfg.character, cfg.style);
      avatarConfig.backgroundColor = "#0A192FFF";
      this.synth = new SpeechSDK.AvatarSynthesizer(speechConfig, avatarConfig);

      const pc = new RTCPeerConnection({
        iceServers: [{ urls: cfg.ice.urls, username: cfg.ice.username, credential: cfg.ice.credential }]
      });
      pc.ontrack = ev => {
        const kind = ev.track.kind;
        this.stage.querySelectorAll(kind).forEach(n => n.remove());
        const el = document.createElement(kind);
        el.srcObject = ev.streams[0]; el.autoplay = true; el.playsInline = true;
        if (kind === "video") el.muted = true;          // el audio sale por el <audio>
        else { el.muted = this.muted; el.id = "avatarAudio"; el.style.display = "none"; }
        this.stage.appendChild(el);
        if (kind === "video") this.setStatus("");
      };
      pc.oniceconnectionstatechange = () => {
        if (["disconnected", "failed", "closed"].includes(pc.iceConnectionState)) this.ready = false;
      };
      pc.addTransceiver("video", { direction: "sendrecv" });
      pc.addTransceiver("audio", { direction: "sendrecv" });
      this.pc = pc;

      await this.synth.startAvatarAsync(pc);
      this.ready = true;
    })();
    try { await this.starting; } finally { this.starting = null; }
  },

  async speak(text) {
    if (!this.enabled || this.muted || !text) return;
    try {
      if (!this.ready) { this.close(); await this.start(); }
      this.stopBtn.hidden = false;
      const r = await this.synth.speakTextAsync(text);
      if (r.reason === SpeechSDK.ResultReason.Canceled) {
        const d = SpeechSDK.CancellationDetails.fromResult(r);
        throw new Error(d.errorDetails || "No se pudo reproducir la voz");
      }
    } catch (e) {
      console.error(e);
      this.ready = false;
      this.setStatus("El avatar se desconectó. Se reconectará con tu próximo mensaje.");
    } finally { this.stopBtn.hidden = true; }
  },

  stop() {
    this.stopBtn.hidden = true;
    if (this.synth && this.ready) { try { this.synth.stopSpeakingAsync(); } catch (_) {} }
  },

  close() {
    try { this.synth && this.synth.close(); } catch (_) {}
    try { this.pc && this.pc.close(); } catch (_) {}
    this.synth = null; this.pc = null; this.ready = false;
    this.stage.querySelectorAll("video,audio").forEach(n => n.remove());
  },

  async enable() {
    this.enabled = true; this.pane.hidden = false; syncDock();
    this.btn.textContent = "🧑‍💼 Desactivar avatar"; this.btn.classList.add("on");
    this.muteBtn.hidden = false;
    try {
      await this.start();
      this.speak(speakable(history[current][history[current].length - 1]?.text || AGENTS[current].welcome));
    } catch (e) {
      console.error(e);
      this.setStatus(`⚠️ ${e.message}`);
      this.ready = false;
    }
  },

  disable() {
    this.enabled = false; this.close(); this.pane.hidden = true; syncDock();
    this.btn.textContent = "🧑‍💼 Activar avatar"; this.btn.classList.remove("on");
    this.muteBtn.hidden = true; this.stopBtn.hidden = true;
  }
};

Avatar.btn.addEventListener("click", () => Avatar.enabled ? Avatar.disable() : Avatar.enable());
Avatar.stopBtn.addEventListener("click", () => Avatar.stop());
Avatar.muteBtn.addEventListener("click", () => {
  Avatar.muted = !Avatar.muted;
  Avatar.muteBtn.textContent = Avatar.muted ? "🔇 Voz silenciada" : "🔊 Voz activada";
  const a = $("avatarAudio"); if (a) a.muted = Avatar.muted;
  if (Avatar.muted) Avatar.stop();
});
window.addEventListener("beforeunload", () => Avatar.close());

renderAgent();
