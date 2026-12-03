
/* ============================================================
   CODAINI - APLICACIÓN PRINCIPAL
   Chat + Historial SQLite + Agentes + Avatar Azure
   Base de datos + Administración CRUD
   Archivo: public/static/app.js
   ============================================================ */


/* ============================================================
   1. UTILIDADES GENERALES
   ============================================================ */

const API_BASE = "";

const $ = id => document.getElementById(id);

const escapeHtml = value =>
  String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#039;");

const el = (tag, cls, text) => {
  const node = document.createElement(tag);

  if (cls) node.className = cls;

  if (text !== undefined && text !== null) {
    node.textContent = text;
  }

  return node;
};

const fmtMoney = value =>
  Number(value || 0).toLocaleString("es-PE", {
    maximumFractionDigits: 2
  });

const fmtDate = iso => {
  if (!iso) return "—";

  const date = new Date(`${iso}T00:00:00`);

  if (Number.isNaN(date.getTime())) return iso;

  return date.toLocaleDateString("es-PE", {
    day: "2-digit",
    month: "short",
    year: "numeric"
  });
};

const fmtTime = iso => {
  if (!iso) return "—";

  const date = new Date(iso);

  if (Number.isNaN(date.getTime())) return iso;

  return date.toLocaleTimeString("es-PE", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit"
  });
};

async function leerRespuesta(res) {
  const data = await res.json().catch(() => ({}));

  if (!res.ok) {
    throw new Error(
      data.error ||
      data.message ||
      `Error HTTP ${res.status}`
    );
  }

  return data;
}


/* ============================================================
   2. MENÚ MÓVIL
   ============================================================ */

const navToggle = $("navToggle");
const navLinks = $("navLinks");

if (navToggle && navLinks) {
  navToggle.addEventListener("click", () => {
    const open = navLinks.classList.toggle("open");

    navToggle.setAttribute("aria-expanded", String(open));
  });

  navLinks.addEventListener("click", event => {
    if (event.target.closest("a")) {
      navLinks.classList.remove("open");
      navToggle.setAttribute("aria-expanded", "false");
    }
  });
}


/* ============================================================
   3. CONFIGURACIÓN DE AGENTES
   ============================================================ */

const AGENTS = {
  agente1: {
    name: "Comercial",

    welcome:
      "¡Hola! Soy el Asistente Comercial de CODAINI. Puedo ayudarte con servicios, tarifas referenciales y plazos. ¿Qué necesitas?",

    suggestions: [
      "¿Cuánto cuesta una landing page básica y cuánto demora?",
      "¿Cuánto cuesta una capacitación in-house para 25 personas?",
      "¿Qué incluye el Plan de Soporte Avanzado?",
      "¿Cuánto dura y cuesta el curso de Introducción a la IA?"
    ]
  },

  agente2: {
    name: "Soporte Técnico",

    welcome:
      "¡Hola! Soy el Asistente de Soporte Técnico de CODAINI. Cuéntame qué incidencia tienes y te guío paso a paso.",

    suggestions: [
      "La página PHP muestra error de conexión con MySQL, ¿qué reviso?",
      "Un usuario no accede a una carpeta compartida del servidor",
      "¿Cómo respaldo una base de datos MySQL antes de actualizar?",
      "¿Cuándo escalo una incidencia a Nivel 2?"
    ]
  }
};

const chatbox = $("chatbox");
const fab = $("fab");
const messagesEl = $("messages");
const suggestionsEl = $("suggestions");
const chatForm = $("chatForm");
const messageInput = $("message");
const sendBtn = $("sendBtn");
const agentTabs = document.querySelectorAll(".tab");

let current = "agente1";

// Mensajes visibles en memoria para cada agente.
const history = {
  agente1: [],
  agente2: []
};

// Identificador remoto de Azure AI Foundry.
// Este identificador permanece administrado por Flask.
const conversation = {
  agente1: null,
  agente2: null
};

// Identificador local de SQLite.
const historyId = {
  agente1: null,
  agente2: null
};

// Evita enviar varios mensajes simultáneamente.
let sending = false;

// Elementos del historial.
let historyPanel = null;
let historyList = null;
let historyToggle = null;


/* ============================================================
   3.1. UTILIDADES DEL HISTORIAL
   ============================================================ */

function formatHistoryDate(value) {
  if (!value) return "Fecha no disponible";

  let date;

  if (String(value).includes("T")) {
    date = new Date(value);
  } else {
    date = new Date(
      String(value).replace(" ", "T") + "Z"
    );
  }

  if (Number.isNaN(date.getTime())) {
    return String(value);
  }

  return date.toLocaleString("es-PE", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit"
  });
}

function createHistoryUI() {
  if (!chatbox || historyPanel) return;

  historyPanel = document.createElement("section");
  historyPanel.id = "historyPanel";
  historyPanel.hidden = true;

  Object.assign(historyPanel.style, {
    padding: "12px",
    margin: "8px 0",
    borderRadius: "12px",
    background: "#f4f7fb",
    border: "1px solid #dce4ee",
    maxHeight: "240px",
    overflowY: "auto"
  });

  const heading = el("div", "history-heading");

  Object.assign(heading.style, {
    display: "flex",
    justifyContent: "space-between",
    alignItems: "center",
    marginBottom: "10px"
  });

  const title = el(
    "strong",
    null,
    "📚 Conversaciones anteriores"
  );

  const refreshButton = el(
    "button",
    null,
    "↻"
  );

  refreshButton.type = "button";
  refreshButton.title = "Actualizar historial";

  Object.assign(refreshButton.style, {
    border: "none",
    background: "transparent",
    cursor: "pointer",
    fontSize: "20px"
  });

  refreshButton.addEventListener("click", () => {
    loadConversations(current);
  });

  heading.append(title, refreshButton);

  historyList = el("div", "history-list");

  Object.assign(historyList.style, {
    display: "flex",
    flexDirection: "column",
    gap: "7px"
  });

  historyPanel.append(heading, historyList);

  // Buscar las herramientas del chat.
  const tools = chatbox.querySelector(".cb-tools");

  if (tools) {
    tools.insertAdjacentElement("afterend", historyPanel);
  } else {
    chatbox.prepend(historyPanel);
  }

  historyToggle = el(
    "button",
    "pill",
    "📚 Historial"
  );

  historyToggle.type = "button";
  historyToggle.id = "historyToggle";

  historyToggle.addEventListener("click", () => {
    const visible = !historyPanel.hidden;

    historyPanel.hidden = visible;

    if (!visible) {
      loadConversations(current);
    }
  });

  if (tools) {
    tools.insertBefore(historyToggle, tools.firstChild);
  } else {
    chatbox.insertBefore(historyToggle, historyPanel);
  }
}


/* ============================================================
   3.2. CARGAR LISTA DE CONVERSACIONES
   ============================================================ */

async function loadConversations(agentKey = current) {
  if (!historyList) return;

  historyList.replaceChildren();

  historyList.appendChild(
    el("p", null, "Cargando conversaciones...")
  );

  try {
    const response = await fetch(
      `${API_BASE}/api/conversations?agent=${encodeURIComponent(agentKey)}`,
      { cache: "no-store" }
    );

    const data = await leerRespuesta(response);

    // Evitar actualizar el agente equivocado.
    if (agentKey !== current) return;

    historyList.replaceChildren();

    const conversations = data.conversations || [];

    if (!conversations.length) {
      historyList.appendChild(
        el(
          "p",
          null,
          "Todavía no tienes conversaciones guardadas."
        )
      );

      return;
    }

    conversations.forEach(item => {
      const row = document.createElement("div");

      Object.assign(row.style, {
        display: "flex",
        alignItems: "center",
        gap: "6px",
        padding: "9px",
        borderRadius: "9px",
        background: "#ffffff",
        border: "1px solid #e0e6ef"
      });

      const openButton = document.createElement("button");

      openButton.type = "button";

      Object.assign(openButton.style, {
        flex: "1",
        minWidth: "0",
        textAlign: "left",
        border: "none",
        background: "transparent",
        cursor: "pointer",
        color: "#172b4d"
      });

      const title = el(
        "strong",
        null,
        item.titulo || "Nueva conversación"
      );

      Object.assign(title.style, {
        display: "block",
        overflow: "hidden",
        textOverflow: "ellipsis",
        whiteSpace: "nowrap",
        fontSize: "12px"
      });

      const date = el(
        "small",
        null,
        formatHistoryDate(
          item.actualizada_en || item.creada_en
        )
      );

      Object.assign(date.style, {
        display: "block",
        marginTop: "4px",
        color: "#718096",
        fontSize: "10px"
      });

      openButton.append(title, date);

      openButton.addEventListener("click", () => {
        loadConversation(item.id);
      });

      const deleteButton = el(
        "button",
        null,
        "🗑️"
      );

      deleteButton.type = "button";
      deleteButton.title = "Eliminar conversación";

      Object.assign(deleteButton.style, {
        border: "none",
        background: "transparent",
        cursor: "pointer",
        padding: "5px"
      });

      deleteButton.addEventListener("click", () => {
        deleteConversation(item.id, item.titulo);
      });

      row.append(openButton, deleteButton);

      historyList.appendChild(row);
    });

  } catch (error) {
    historyList.replaceChildren(
      el(
        "p",
        null,
        `No se pudo cargar el historial: ${error.message}`
      )
    );

    console.error("Error cargando historial:", error);
  }
}


/* ============================================================
   3.3. RECUPERAR UNA CONVERSACIÓN
   ============================================================ */

async function loadConversation(id) {
  try {
    const response = await fetch(
      `${API_BASE}/api/conversations/${encodeURIComponent(id)}`,
      { cache: "no-store" }
    );

    const data = await leerRespuesta(response);

    if (data.agente !== current) {
      throw new Error(
        "Esta conversación pertenece a otro agente."
      );
    }

    historyId[current] = data.id;

    // El identificador de Foundry no se expone al usuario.
    conversation[current] = null;

    const storedMessages =
      data.mensajes || data.messages || [];

    history[current] = storedMessages.map(item => {
      let tools = item.herramientas ?? item.tools ?? [];

      if (typeof tools === "string") {
        try {
          tools = JSON.parse(tools);
        } catch {
          tools = [];
        }
      }

      return {
        text: item.contenido ?? item.content ?? "",
        type: item.tipo === "user" ? "user" : "bot",
        tools: Array.isArray(tools) ? tools : []
      };
    });

    renderAgent();

    historyPanel.hidden = true;

    messageInput?.focus();

  } catch (error) {
    alert(
      `No se pudo recuperar la conversación: ${error.message}`
    );

    console.error(error);
  }
}


/* ============================================================
   3.4. ELIMINAR CONVERSACIÓN
   ============================================================ */

async function deleteConversation(id, title = "") {
  const confirmed = confirm(
    `¿Eliminar la conversación "${title || "seleccionada"}"?\n\nEsta acción no se puede deshacer.`
  );

  if (!confirmed) return;

  try {
    const response = await fetch(
      `${API_BASE}/api/conversations/${encodeURIComponent(id)}`,
      { method: "DELETE" }
    );

    await leerRespuesta(response);

    if (Number(historyId[current]) === Number(id)) {
      historyId[current] = null;
      conversation[current] = null;
      history[current] = [];

      renderAgent();
    }

    await loadConversations(current);

  } catch (error) {
    alert(
      `No se pudo eliminar la conversación: ${error.message}`
    );
  }
}


/* ============================================================
   4. FORMATO DE RESPUESTAS DEL CHAT
   ============================================================ */

const inline = text =>
  escapeHtml(text)
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/`([^`]+)`/g, "<code>$1</code>");

function renderText(text) {
  const clean = String(text || "").replace(/【[^】]*】/g, "");

  let html = "";
  let list = null;

  const closeList = () => {
    if (list) {
      html += `</${list}>`;
      list = null;
    }
  };

  for (const raw of clean.split("\n")) {
    const line = raw.trimEnd();

    let match;

    if ((match = line.match(/^\s*\d+[.)]\s+(.*)/))) {
      if (list !== "ol") {
        closeList();
        html += "<ol>";
        list = "ol";
      }

      html += `<li>${inline(match[1])}</li>`;
    }

    else if ((match = line.match(/^\s*[-*•]\s+(.*)/))) {
      if (list !== "ul") {
        closeList();
        html += "<ul>";
        list = "ul";
      }

      html += `<li>${inline(match[1])}</li>`;
    }

    else if (!line.trim()) {
      closeList();
    }

    else {
      closeList();

      html += `<p>${inline(
        line.replace(/^#+\s*/, "")
      )}</p>`;
    }
  }

  closeList();

  return html;
}


/* ============================================================
   5. TEXTO PARA EL AVATAR
   ============================================================ */

function speakable(text) {
  let result = String(text || "")
    .replace(/【[^】]*】/g, "")
    .replace(/```[\s\S]*?```/g, " ")
    .replace(/[*_`#>]/g, "")
    .replace(/^\s*[-•]\s+/gm, "")
    .replace(/S\/\s?([\d.,]+)/g, "$1 soles")
    .replace(/\n+/g, ". ")
    .replace(/\s+/g, " ")
    .trim();

  if (result.length > 700) {
    result = result.slice(0, 700);

    const cut = Math.max(
      result.lastIndexOf(". "),
      result.lastIndexOf("? "),
      result.lastIndexOf("! ")
    );

    result =
      (cut > 200 ? result.slice(0, cut + 1) : result) +
      " El detalle completo está en el chat.";
  }

  return result;
}


/* ============================================================
   6. MENSAJES
   ============================================================ */

const TOOL_LABELS = {
  consultar_tarifas: "tarifas",
  consultar_cursos: "cursos y cupos"
};

function addMessage(
  text,
  type,
  save = true,
  tools = [],
  agentKey = current
) {
  if (!messagesEl) return;

  const item = document.createElement("div");

  item.className = `message ${type}`;

  if (type === "bot") {
    item.innerHTML = renderText(text);
  } else {
    item.textContent = text;
  }

  if (tools.length) {
    const badge = el("small", "tool-badge");

    badge.textContent =
      "🗄️ Consultado en base de datos: " +
      tools.map(tool => TOOL_LABELS[tool] || tool).join(", ");

    item.appendChild(badge);
  }

  messagesEl.appendChild(item);
  messagesEl.scrollTop = messagesEl.scrollHeight;

  if (save) {
    history[agentKey].push({
      text,
      type,
      tools
    });
  }
}

function showTyping(agentKey = current) {
  if (!messagesEl || agentKey !== current) return;

  const item = document.createElement("div");

  item.className = "message bot typing";
  item.id = "typing";

  item.innerHTML = "<span></span><span></span><span></span>";

  messagesEl.appendChild(item);
  messagesEl.scrollTop = messagesEl.scrollHeight;
}

function hideTyping() {
  $("typing")?.remove();
}


/* ============================================================
   7. CAMBIO DE AGENTE
   ============================================================ */

function renderAgent() {
  if (!messagesEl || !suggestionsEl) return;

  messagesEl.replaceChildren();

  if (history[current].length === 0) {
    addMessage(
      AGENTS[current].welcome,
      "bot",
      false
    );
  } else {
    history[current].forEach(message => {
      addMessage(
        message.text,
        message.type,
        false,
        message.tools || []
      );
    });
  }

  suggestionsEl.replaceChildren();

  AGENTS[current].suggestions.forEach(question => {
    const chip = document.createElement("button");

    chip.type = "button";
    chip.className = "chip";
    chip.textContent = question;

    chip.addEventListener("click", () => send(question));

    suggestionsEl.appendChild(chip);
  });

  hideTyping();
}

function setAgent(key) {
  if (!AGENTS[key]) return;

  current = key;

  agentTabs.forEach(tab => {
    tab.classList.toggle(
      "active",
      tab.dataset.agent === key
    );
  });

  if (typeof Avatar !== "undefined") {
    Avatar.stop();
  }

  renderAgent();

  if (historyPanel && !historyPanel.hidden) {
    loadConversations(key);
  }
}


/* ============================================================
   8. APERTURA Y CIERRE DEL CHAT
   ============================================================ */

function syncDock() {
  if (!chatbox) return;

  const avatarOn =
    !chatbox.hidden &&
    typeof Avatar !== "undefined" &&
    Avatar.enabled;

  chatbox.classList.toggle("docked", avatarOn);

  document.body.classList.toggle("avatar-on", avatarOn);
}

function openChat(key) {
  if (!chatbox) return;

  chatbox.hidden = false;

  if (fab) fab.hidden = true;

  if (key && key !== current) {
    setAgent(key);
  }

  syncDock();

  messageInput?.focus();
}

function closeChat() {
  if (typeof Avatar !== "undefined") {
    Avatar.stop();
  }

  if (chatbox) chatbox.hidden = true;
  if (fab) fab.hidden = false;

  syncDock();
}

fab?.addEventListener("click", () => openChat());

$("closeChat")?.addEventListener("click", closeChat);

document.querySelectorAll("[data-open-chat]").forEach(button => {
  button.addEventListener("click", () => {
    openChat(button.dataset.openChat);
  });
});

agentTabs.forEach(tab => {
  tab.addEventListener("click", () => {
    setAgent(tab.dataset.agent);
    messageInput?.focus();
  });
});


/* ============================================================
   9. NUEVA CONVERSACIÓN
   ============================================================ */

$("resetBtn")?.addEventListener("click", () => {
  // No eliminar las conversaciones anteriores de SQLite.
  // Simplemente desvincular la conversación activa.

  history[current] = [];

  historyId[current] = null;
  conversation[current] = null;

  Avatar.stop();

  renderAgent();

  if (historyPanel) {
    historyPanel.hidden = true;
  }

  loadConversations(current);

  messageInput?.focus();
});


/* ============================================================
   10. ENVÍO DE MENSAJES + AZURE AI FOUNDRY + SQLITE
   ============================================================ */

async function send(message) {
  const text = String(message || "").trim();

  if (!text || sending || !sendBtn || !messageInput) {
    return;
  }

  const agentAtSend = current;

  sending = true;

  addMessage(text, "user", true, [], agentAtSend);

  messageInput.value = "";
  sendBtn.disabled = true;

  showTyping(agentAtSend);
  Avatar.stop();

  try {
    const response = await fetch(`${API_BASE}/api/chat`, {
      method: "POST",

      headers: {
        "Content-Type": "application/json"
      },

      body: JSON.stringify({
        agent: agentAtSend,
        message: text,

        // ID local de SQLite.
        history_id: historyId[agentAtSend],

        // Compatibilidad con el contexto remoto anterior.
        conversation_id: conversation[agentAtSend]
      })
    });

    const data = await leerRespuesta(response);

    // SQLite devuelve el identificador local.
    if (data.history_id !== undefined) {
      historyId[agentAtSend] = data.history_id;
    }

    // Foundry devuelve el identificador remoto.
    if (data.conversation_id !== undefined) {
      conversation[agentAtSend] = data.conversation_id;
    }

    const tools = Array.isArray(data.tools_used)
      ? data.tools_used
      : [];

    if (tools.length || (DB.modal && !DB.modal.hidden)) {
      DB.load();
    }

    hideTyping();

    if (data.context_reset) {
      const notice =
        "ℹ️ La conversación remota anterior dejó de estar disponible. Se inició un nuevo contexto.";

      history[agentAtSend].push({
        text: notice,
        type: "error"
      });

      if (agentAtSend === current) {
        addMessage(
          notice,
          "error",
          false,
          [],
          agentAtSend
        );
      }
    }

    const reply = data.reply || "No se recibió una respuesta del asistente.";

    history[agentAtSend].push({
      text: reply,
      type: "bot",
      tools
    });

    if (agentAtSend === current) {
      addMessage(
        reply,
        "bot",
        false,
        tools,
        agentAtSend
      );

      Avatar.speak(speakable(reply));
    }

    // Actualizar la lista si está abierta.
    if (
      historyPanel &&
      !historyPanel.hidden &&
      agentAtSend === current
    ) {
      loadConversations(agentAtSend);
    }

  } catch (error) {
    hideTyping();

    const messageError =
      error.message === "Failed to fetch"
        ? "No hay conexión con el servidor. Verifica que Flask esté en ejecución."
        : error.message;

    history[agentAtSend].push({
      text: `⚠️ ${messageError}`,
      type: "error"
    });

    if (agentAtSend === current) {
      addMessage(
        `⚠️ ${messageError}`,
        "error",
        false
      );
    }

    console.error("Error enviando mensaje:", error);

  } finally {
    sending = false;

    sendBtn.disabled = false;

    if (agentAtSend === current) {
      messageInput.focus();
    }
  }
}

chatForm?.addEventListener("submit", event => {
  event.preventDefault();

  send(messageInput.value);
});


/* ============================================================
   11. AVATAR AZURE AI SPEECH
   ============================================================ */

const Avatar = {
  synth: null,
  pc: null,

  ready: false,
  starting: null,
  enabled: false,
  muted: false,

  pane: $("avatarPane"),
  stage: $("avatarStage"),
  status: $("avatarStatus"),

  btn: $("avatarBtn"),
  muteBtn: $("muteBtn"),
  stopBtn: $("stopBtn"),

  setStatus(message) {
    if (!this.status) return;

    this.status.textContent = message;
    this.status.hidden = !message;
  },

  async start() {
    if (this.ready && this.synth) return;

    if (this.starting) {
      await this.starting;
      if (this.ready && this.synth) return;
    }

    const startPromise = (async () => {
      if (typeof SpeechSDK === "undefined") {
        throw new Error(
          "No se cargó el SDK de Speech. Revisa tu conexión."
        );
      }

      this.setStatus("Conectando avatar…");

      const response = await fetch(
        `${API_BASE}/api/avatar/config`
      );

      const cfg = await leerRespuesta(response);

      const speechConfig =
        SpeechSDK.SpeechConfig.fromAuthorizationToken(
          cfg.token,
          cfg.region
        );

      speechConfig.speechSynthesisVoiceName = cfg.voice;

      const avatarConfig = new SpeechSDK.AvatarConfig(
        cfg.character,
        cfg.style
      );

      avatarConfig.backgroundColor = "#0A192FFF";

      const synth = new SpeechSDK.AvatarSynthesizer(
        speechConfig,
        avatarConfig
      );

      const pc = new RTCPeerConnection({
        iceServers: [
          {
            urls: cfg.ice.urls,
            username: cfg.ice.username,
            credential: cfg.ice.credential
          }
        ]
      });

      pc.ontrack = event => {
        if (!this.stage) return;

        const kind = event.track.kind;

        this.stage
          .querySelectorAll(kind)
          .forEach(node => node.remove());

        const media = document.createElement(kind);

        media.srcObject = event.streams[0];
        media.autoplay = true;
        media.playsInline = true;

        if (kind === "video") {
          media.muted = true;
        } else {
          media.muted = this.muted;
          media.id = "avatarAudio";
          media.style.display = "none";
        }

        this.stage.appendChild(media);

        if (kind === "video") {
          this.setStatus("");
        }
      };

      pc.oniceconnectionstatechange = () => {
        if (
          pc === this.pc &&
          ["failed", "closed"].includes(pc.iceConnectionState)
        ) {
          this.ready = false;
        }
      };

      pc.addTransceiver("video", {
        direction: "sendrecv"
      });

      pc.addTransceiver("audio", {
        direction: "sendrecv"
      });

      this.synth = synth;
      this.pc = pc;

      await synth.startAvatarAsync(pc);

      if (!this.enabled || this.synth !== synth) {
        try {
          synth.close();
        } catch (error) {
          console.warn(error);
        }
        try {
          pc.close();
        } catch (error) {
          console.warn(error);
        }
        return;
      }

      this.ready = true;
    })();

    this.starting = startPromise;

    try {
      await startPromise;
    } finally {
      if (this.starting === startPromise) {
        this.starting = null;
      }
    }
  },

  async speak(text) {
    if (!this.enabled || this.muted || !text) return;

    try {
      if (this.starting) {
        await this.starting;
      }

      if (!this.ready || !this.synth) {
        this.close();
        await this.start();
      }

      if (!this.enabled || this.muted || !this.ready || !this.synth) {
        return;
      }

      if (this.stopBtn) {
        this.stopBtn.hidden = false;
      }

      const synth = this.synth;
      const result = await synth.speakTextAsync(text);

      if (
        result.reason === SpeechSDK.ResultReason.Canceled
      ) {
        const details =
          SpeechSDK.CancellationDetails.fromResult(result);

        throw new Error(
          details.errorDetails || "No se pudo reproducir la voz."
        );
      }

    } catch (error) {
      console.error(error);

      this.ready = false;

      this.setStatus(
        "El avatar se desconectó. Se reconectará con tu próximo mensaje."
      );

    } finally {
      if (this.stopBtn) {
        this.stopBtn.hidden = true;
      }
    }
  },

  stop() {
    if (this.stopBtn) {
      this.stopBtn.hidden = true;
    }

    if (this.synth && this.ready) {
      try {
        this.synth.stopSpeakingAsync(
          () => {},
          error => console.warn(error)
        );
      } catch (error) {
        console.warn(error);
      }
    }
  },

  close() {
    const synth = this.synth;
    const pc = this.pc;

    this.synth = null;
    this.pc = null;
    this.ready = false;

    try {
      if (synth) {
        synth.close();
      }
    } catch (error) {
      console.warn(error);
    }

    try {
      if (pc) {
        pc.close();
      }
    } catch (error) {
      console.warn(error);
    }

    this.stage?.querySelectorAll("video,audio").forEach(node => {
      node.remove();
    });
  },

  async enable() {
    this.enabled = true;

    if (this.pane) {
      this.pane.hidden = false;
    }

    syncDock();

    if (this.btn) {
      this.btn.textContent = "🧑‍💼 Desactivar avatar";
      this.btn.classList.add("on");
    }

    if (this.muteBtn) {
      this.muteBtn.hidden = false;
    }

    try {
      await this.start();

      if (!this.enabled || !this.ready || !this.synth) return;

      const lastMessage =
        [...history[current]]
          .reverse()
          .find(item => item.type === "bot")?.text ||
        AGENTS[current].welcome;

      await this.speak(speakable(lastMessage));

    } catch (error) {
      console.error(error);

      this.setStatus(`⚠️ ${error.message}`);

      this.ready = false;
    }
  },

  disable() {
    this.enabled = false;

    this.stop();
    this.close();

    if (this.pane) {
      this.pane.hidden = true;
    }

    syncDock();

    if (this.btn) {
      this.btn.textContent = "🧑‍💼 Activar avatar";
      this.btn.classList.remove("on");
    }

    if (this.muteBtn) {
      this.muteBtn.hidden = true;
    }

    if (this.stopBtn) {
      this.stopBtn.hidden = true;
    }
  }
};

Avatar.btn?.addEventListener("click", () => {
  Avatar.enabled ? Avatar.disable() : Avatar.enable();
});

Avatar.stopBtn?.addEventListener("click", () => {
  Avatar.stop();
});

Avatar.muteBtn?.addEventListener("click", () => {
  Avatar.muted = !Avatar.muted;

  Avatar.muteBtn.textContent = Avatar.muted
    ? "🔇 Voz silenciada"
    : "🔊 Voz activada";

  const audio = $("avatarAudio");

  if (audio) {
    audio.muted = Avatar.muted;
  }

  if (Avatar.muted) {
    Avatar.stop();
  }
});

window.addEventListener("beforeunload", () => {
  Avatar.close();
});


/* ============================================================
   12. BASE DE DATOS: TARIFAS Y CAPACITACIONES
   ============================================================ */

function priceText(service) {
  const minimum = Number(service.precio_min);
  const maximum = Number(service.precio_max);

  if (minimum === maximum) {
    return `S/ ${fmtMoney(minimum)}`;
  }

  return `S/ ${fmtMoney(minimum)} – ${fmtMoney(maximum)}`;
}

const UNIT = {
  mes: "/ mes",
  año: "/ año"
};

function renderTarifas(servicios) {
  const grid = $("tarifasGrid");

  if (!grid || !Array.isArray(servicios)) return;

  const items = servicios.filter(service =>
    service.vigente &&
    service.categoria !== "capacitacion"
  );

  grid.replaceChildren();

  items.forEach(service => {
    const card = el("article", "price");

    const heading = el("h3");

    const match = service.nombre.match(/^(.*?)\s*\((.*)\)$/);

    heading.append(
      match ? match[1] + " " : service.nombre
    );

    if (match) {
      heading.append(
        el("small", null, `(${match[2]})`)
      );
    }

    const amount = el(
      "p",
      "amount",
      priceText(service)
    );

    if (UNIT[service.unidad]) {
      amount.append(
        " ",
        el("small", null, UNIT[service.unidad])
      );
    }

    card.append(
      heading,
      amount,
      el("p", "time", service.plazo)
    );

    grid.appendChild(card);
  });
}

function renderCursos(data) {
  const grid = $("cursosGrid");

  if (!grid || !data || !Array.isArray(data.cursos)) {
    return;
  }

  grid.replaceChildren();

  const courses = data.cursos.filter(course => course.vigente);

  courses.forEach(course => {
    const card = el("article", "course");

    card.append(
      el("h3", null, course.nombre),
      el(
        "p",
        null,
        `${course.horas} horas · ${course.duracion}`
      ),
      el(
        "strong",
        null,
        `S/ ${fmtMoney(course.precio_participante)}`
      )
    );

    const nextConvocation = (data.convocatorias || [])
      .filter(item =>
        item.curso === course.nombre &&
        item.estado === "abierta" &&
        Number(item.cupos_disponibles) > 0
      )
      .sort((a, b) =>
        a.fecha_inicio.localeCompare(b.fecha_inicio)
      )[0];

    const badge = el(
      "span",
      nextConvocation ? "seats" : "seats full",
      nextConvocation
        ? `Próximo inicio ${fmtDate(nextConvocation.fecha_inicio)} · ${nextConvocation.cupos_disponibles} cupos`
        : "Sin cupos por ahora"
    );

    card.appendChild(badge);

    grid.appendChild(card);
  });

  const inHouse = (data.servicios || []).filter(service =>
    service.vigente &&
    service.categoria === "capacitacion"
  );

  if (inHouse.length) {
    const card = el("article", "course corp");

    card.append(
      el("h3", null, "In-house para empresas")
    );

    const paragraph = el("p");

    inHouse.forEach((service, index) => {
      const match = service.nombre.match(/\((.*)\)/);

      if (index) {
        paragraph.append(document.createElement("br"));
      }

      const label = match
        ? match[1][0].toUpperCase() + match[1].slice(1)
        : service.nombre;

      paragraph.append(
        `${label}: S/ ${fmtMoney(service.precio_min)}`
      );
    });

    card.append(
      paragraph,
      el("strong", null, "Por curso")
    );

    grid.appendChild(card);
  }
}


/* ============================================================
   13. CONFIGURACIÓN DE TABLAS
   ============================================================ */

const TABLES = {
  servicios: {
    cols: [
      ["id", "ID"],
      ["codigo", "Código"],
      ["nombre", "Servicio"],
      ["categoria", "Categoría"],
      ["precio_min", "Mín (S/)"],
      ["precio_max", "Máx (S/)"],
      ["unidad", "Unidad"],
      ["plazo", "Plazo"],
      ["vigente", "Vigente"],
      ["actualizado_en", "Actualizado"]
    ],
    key: "id"
  },

  cursos: {
    cols: [
      ["id", "ID"],
      ["codigo", "Código"],
      ["nombre", "Curso"],
      ["horas", "Horas"],
      ["duracion", "Duración"],
      ["precio_participante", "Precio (S/)"],
      ["vigente", "Vigente"]
    ],
    key: "id"
  },

  convocatorias: {
    cols: [
      ["id", "ID"],
      ["curso", "Curso"],
      ["fecha_inicio", "Inicio"],
      ["modalidad", "Modalidad"],
      ["cupos_totales", "Cupos totales"],
      ["cupos_disponibles", "Disponibles"],
      ["estado", "Estado"]
    ],
    key: "id"
  },

  consultas: {
    cols: [
      ["hora", "Hora"],
      ["funcion", "Función"],
      ["argumentos", "Parámetros"],
      ["filas", "Filas"],
      ["estado", "Resultado"]
    ],
    key: null
  },

  conversaciones: {
    cols: [
      ["id", "ID"],
      ["agente", "Agente"],
      ["titulo", "Título"],
      ["total_mensajes", "Mensajes"],
      ["creada_en", "Creada"],
      ["actualizada_en", "Actualizada"]
    ],
    key: "id"
  },

  mensajes: {
    cols: [
      ["id", "ID"],
      ["conversacion_id", "Conv."],
      ["agente", "Agente"],
      ["tipo", "Tipo"],
      ["contenido", "Mensaje"],
      ["herramientas", "Herramientas"],
      ["creado_en", "Fecha"]
    ],
    key: "id"
  }
};


/* ============================================================
   14. ADMINISTRACIÓN CRUD
   ============================================================ */

const Admin = {
  token: "",
  autorizado: false,
  editing: null,

  get tokenInput() {
    return $("dbAdminToken");
  },

  get status() {
    return $("adminAccessStatus");
  },

  get formContainer() {
    return $("adminFormContainer");
  },

  get searchInput() {
    return $("dbSearch");
  },

  setStatus(message, success = false) {
    if (!this.status) return;

    this.status.textContent = message;
    this.status.classList.toggle("authorized", success);
  },

  async request(url, method = "GET", data = null) {
    if (!this.token) {
      throw new Error(
        "Primero debes verificar el acceso administrativo."
      );
    }

    const options = {
      method,
      headers: {
        "X-Admin-Token": this.token
      }
    };

    if (data !== null) {
      options.headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(data);
    }

    const response = await fetch(
      `${API_BASE}${url}`,
      options
    );

    return leerRespuesta(response);
  },

  async verify() {
    const token = this.tokenInput?.value.trim();

    if (!token) {
      this.setStatus("Introduce el token administrativo.");
      return;
    }

    this.token = token;

    try {
      await this.request("/api/admin/verify");

      this.autorizado = true;

      this.setStatus(
        "✓ Acceso administrativo autorizado.",
        true
      );

      this.updateControls();

      DB.render();

    } catch (error) {
      this.token = "";
      this.autorizado = false;

      this.setStatus(`✕ ${error.message}`);

      this.updateControls();
    }
  },

  logout() {
    this.token = "";
    this.autorizado = false;
    this.editing = null;

    if (this.tokenInput) {
      this.tokenInput.value = "";
    }

    this.setStatus("Sesión administrativa cerrada.");

    this.closeForm();
    this.updateControls();
    DB.render();
  },

  updateControls() {
    document.querySelectorAll("[data-create]").forEach(button => {
      button.disabled = !this.autorizado;
    });

    const logoutButton = $("adminLogoutBtn");

    if (logoutButton) {
      logoutButton.hidden = !this.autorizado;
    }

    const lock = $("adminLock");

    if (lock) {
      lock.textContent = this.autorizado
        ? "✓ Administrador autorizado"
        : "🔒 Acceso restringido";

      lock.classList.toggle("authorized", this.autorizado);
    }
  },

  openForm(tipo, registro = null) {
    if (!this.autorizado) {
      alert("Debes verificar el acceso administrativo primero.");
      return;
    }

    if (!this.formContainer) {
      alert("No se encontró el contenedor del formulario en index.html.");
      return;
    }

    this.editing = registro
      ? { tipo, id: registro.id }
      : null;

    const isEdit = Boolean(registro);

    const title = isEdit
      ? `Editar ${tipo}`
      : `Nuevo registro: ${tipo}`;

    let fields = "";

    if (tipo === "servicios") {
      fields = `
        <div class="admin-fields">

          <label class="admin-field">
            Código
            <input name="codigo" required maxlength="80"
              value="${escapeHtml(registro?.codigo || "")}">
          </label>

          <label class="admin-field">
            Nombre del servicio
            <input name="nombre" required maxlength="180"
              value="${escapeHtml(registro?.nombre || "")}">
          </label>

          <label class="admin-field">
            Categoría
            <select name="categoria" required>
              ${this.option("software", "Software", registro?.categoria)}
              ${this.option("videojuegos", "Videojuegos", registro?.categoria)}
              ${this.option("soporte", "Soporte", registro?.categoria)}
              ${this.option("hosting", "Hosting", registro?.categoria)}
              ${this.option("capacitacion", "Capacitación", registro?.categoria)}
            </select>
          </label>

          <label class="admin-field">
            Precio mínimo (S/)
            <input name="precio_min" type="number" min="0" step="0.01"
              required value="${escapeHtml(registro?.precio_min ?? 0)}">
          </label>

          <label class="admin-field">
            Precio máximo (S/)
            <input name="precio_max" type="number" min="0" step="0.01"
              required value="${escapeHtml(registro?.precio_max ?? 0)}">
          </label>

          <label class="admin-field">
            Unidad
            <input name="unidad" required maxlength="40"
              placeholder="proyecto, mes, año..."
              value="${escapeHtml(registro?.unidad || "proyecto")}">
          </label>

          <label class="admin-field">
            Plazo de entrega
            <input name="plazo" required maxlength="100"
              value="${escapeHtml(registro?.plazo || "")}">
          </label>

          <label class="admin-check">
            <input name="vigente" type="checkbox"
              ${registro ? (registro.vigente ? "checked" : "") : "checked"}>
            Servicio vigente
          </label>

        </div>
      `;
    }

    else if (tipo === "cursos") {
      fields = `
        <div class="admin-fields">

          <label class="admin-field">
            Código
            <input name="codigo" required maxlength="80"
              value="${escapeHtml(registro?.codigo || "")}">
          </label>

          <label class="admin-field">
            Nombre del curso
            <input name="nombre" required maxlength="180"
              value="${escapeHtml(registro?.nombre || "")}">
          </label>

          <label class="admin-field">
            Horas
            <input name="horas" type="number" min="1" step="1"
              required value="${escapeHtml(registro?.horas ?? 20)}">
          </label>

          <label class="admin-field">
            Duración
            <input name="duracion" required maxlength="80"
              placeholder="1 mes, 3 semanas..."
              value="${escapeHtml(registro?.duracion || "")}">
          </label>

          <label class="admin-field">
            Precio por participante (S/)
            <input name="precio_participante" type="number"
              min="0" step="0.01" required
              value="${escapeHtml(registro?.precio_participante ?? 0)}">
          </label>

          <label class="admin-check">
            <input name="vigente" type="checkbox"
              ${registro ? (registro.vigente ? "checked" : "") : "checked"}>
            Curso vigente
          </label>

        </div>
      `;
    }

    else if (tipo === "convocatorias") {
      const courses = DB.data?.tablas?.cursos || [];

      if (!courses.length) {
        alert("No hay cursos registrados. Primero crea un curso.");
        return;
      }

      const courseOptions = courses.map(course => {
        const selected =
          Number(registro?.curso_id) === Number(course.id)
            ? "selected"
            : "";

        return `
          <option value="${course.id}" ${selected}>
            ${escapeHtml(course.nombre)}
          </option>
        `;
      }).join("");

      fields = `
        <div class="admin-fields">

          <label class="admin-field">
            Curso
            <select name="curso_id" required>
              ${courseOptions}
            </select>
          </label>

          <label class="admin-field">
            Fecha de inicio
            <input name="fecha_inicio" type="date" required
              value="${escapeHtml(registro?.fecha_inicio || "")}">
          </label>

          <label class="admin-field">
            Modalidad
            <select name="modalidad" required>
              ${this.option("presencial", "Presencial", registro?.modalidad)}
              ${this.option("virtual", "Virtual", registro?.modalidad)}
            </select>
          </label>

          <label class="admin-field">
            Cupos totales
            <input name="cupos_totales" type="number" min="1"
              step="1" required
              value="${escapeHtml(registro?.cupos_totales ?? 20)}">
          </label>

          <label class="admin-field">
            Cupos disponibles
            <input name="cupos_disponibles" type="number" min="0"
              step="1" required
              value="${escapeHtml(registro?.cupos_disponibles ?? 20)}">
          </label>

          <label class="admin-field">
            Estado
            <select name="estado" required>
              ${this.option("abierta", "Abierta", registro?.estado)}
              ${this.option("llena", "Llena", registro?.estado)}
              ${this.option("cerrada", "Cerrada", registro?.estado)}
            </select>
          </label>

        </div>
      `;
    }

    this.formContainer.innerHTML = `
      <form class="admin-form" id="adminRecordForm">

        <div class="admin-form-head">
          <h4>${title}</h4>

          <button type="button"
            class="icon-btn"
            id="adminCloseForm"
            aria-label="Cerrar formulario">
            ✕
          </button>
        </div>

        ${fields}

        <div class="admin-form-actions">
          <button class="btn btn-sm" type="submit">
            ${isEdit ? "Guardar cambios" : "Crear registro"}
          </button>

          <button class="btn btn-ghost btn-sm"
            type="button" id="adminCancelForm">
            Cancelar
          </button>
        </div>

        <p class="admin-help">
          Los datos se validarán antes de enviarse al servidor.
        </p>

      </form>
    `;

    this.formContainer.hidden = false;

    $("adminRecordForm")?.addEventListener("submit", event => {
      event.preventDefault();
      this.saveForm(tipo);
    });

    $("adminCloseForm")?.addEventListener("click", () => {
      this.closeForm();
    });

    $("adminCancelForm")?.addEventListener("click", () => {
      this.closeForm();
    });

    this.formContainer.scrollIntoView({
      behavior: "smooth",
      block: "nearest"
    });
  },

  option(value, label, selectedValue) {
    const selected =
      String(value) === String(selectedValue)
        ? "selected"
        : "";

    return `
      <option value="${escapeHtml(value)}" ${selected}>
        ${escapeHtml(label)}
      </option>
    `;
  },

  closeForm() {
    if (this.formContainer) {
      this.formContainer.replaceChildren();
      this.formContainer.hidden = true;
    }

    this.editing = null;
  },

  getFormData(tipo) {
    const form = $("adminRecordForm");

    if (!form) {
      throw new Error("No se encontró el formulario.");
    }

    const values = new FormData(form);
    const get = name => values.get(name);

    if (tipo === "servicios") {
      return {
        codigo: String(get("codigo") || "").trim(),
        nombre: String(get("nombre") || "").trim(),
        categoria: get("categoria"),
        precio_min: Number(get("precio_min")),
        precio_max: Number(get("precio_max")),
        unidad: String(get("unidad") || "").trim(),
        plazo: String(get("plazo") || "").trim(),
        vigente: form.elements.vigente.checked
      };
    }

    if (tipo === "cursos") {
      return {
        codigo: String(get("codigo") || "").trim(),
        nombre: String(get("nombre") || "").trim(),
        horas: Number(get("horas")),
        duracion: String(get("duracion") || "").trim(),
        precio_participante: Number(get("precio_participante")),
        vigente: form.elements.vigente.checked
      };
    }

    if (tipo === "convocatorias") {
      return {
        curso_id: Number(get("curso_id")),
        fecha_inicio: get("fecha_inicio"),
        modalidad: get("modalidad"),
        cupos_totales: Number(get("cupos_totales")),
        cupos_disponibles: Number(get("cupos_disponibles")),
        estado: get("estado")
      };
    }

    throw new Error("Tipo de registro desconocido.");
  },

  validateClient(tipo, data) {
    if (tipo === "servicios") {
      if (
        data.precio_min < 0 ||
        data.precio_max < data.precio_min
      ) {
        throw new Error("Revisa el precio mínimo y máximo.");
      }
    }

    if (tipo === "cursos") {
      if (
        data.horas <= 0 ||
        data.precio_participante < 0
      ) {
        throw new Error("Las horas o el precio no son válidos.");
      }
    }

    if (tipo === "convocatorias") {
      if (
        data.cupos_totales <= 0 ||
        data.cupos_disponibles < 0 ||
        data.cupos_disponibles > data.cupos_totales
      ) {
        throw new Error("Los cupos ingresados no son válidos.");
      }
    }
  },

  async saveForm(tipo) {
    try {
      const data = this.getFormData(tipo);

      this.validateClient(tipo, data);

      const editing = this.editing;

      const url = editing
        ? `/api/admin/${tipo}/${editing.id}`
        : `/api/admin/${tipo}`;

      const method = editing ? "PUT" : "POST";

      const result = await this.request(url, method, data);

      this.closeForm();

      this.setStatus(
        result.message || "Registro guardado correctamente.",
        true
      );

      await DB.load();

      DB.tab = tipo;
      DB.updateActiveTab();
      DB.render();

    } catch (error) {
      alert(error.message);
    }
  },

  async deleteRecord(tipo, id, name) {
    if (!this.autorizado) {
      alert("No tienes autorización administrativa.");
      return;
    }

    const confirmed = confirm(
      `¿Seguro que deseas eliminar "${name}"?\n\nEsta acción no se puede deshacer.`
    );

    if (!confirmed) return;

    try {
      const result = await this.request(
        `/api/admin/${tipo}/${id}`,
        "DELETE"
      );

      this.setStatus(
        result.message || "Registro eliminado correctamente.",
        true
      );

      await DB.load();

      DB.render();

    } catch (error) {
      alert(error.message);
    }
  }
};


/* ============================================================
   15. TABLAS Y PANEL DE BASE DE DATOS
   ============================================================ */

const DB = {
  data: null,
  tab: "servicios",
  timer: null,
  prev: new Map(),

  modal: $("dbModal"),
  body: $("dbBody"),

  async load() {
    try {
      const response = await fetch(
        `${API_BASE}/api/db`,
        { cache: "no-store" }
      );

      const data = await leerRespuesta(response);

      this.data = data;

      const stamp = data.generado_en
        ? fmtTime(data.generado_en)
        : "Actualizado";

      document.querySelectorAll(".stamp").forEach(node => {
        node.textContent = stamp;
      });

      if (data.tablas) {
        renderTarifas(data.tablas.servicios || []);
        renderCursos(data.tablas);
      }

      if (this.modal && !this.modal.hidden) {
        this.setStatus(
          `Conectada · última lectura ${stamp}`,
          true
        );

        this.render();
      }

    } catch (error) {
      if (this.modal && !this.modal.hidden) {
        this.setStatus(
          `⚠️ ${error.message}`,
          false
        );
      }

      console.error(
        "Error cargando base de datos:",
        error
      );
    }
  },

  setStatus(message, ok) {
    const status = $("dbStatus");
    const dot = $("dbDot");

    if (status) {
      status.textContent = message;
    }

    if (dot) {
      dot.classList.toggle("off", !ok);
    }
  },

  rows(tab) {
    if (!this.data) return [];

    if (tab === "consultas") {
      return this.data.consultas || [];
    }

    return this.data.tablas?.[tab] || [];
  },

  updateActiveTab() {
    document.querySelectorAll(".dbtab").forEach(button => {
      button.classList.toggle(
        "active",
        button.dataset.tab === this.tab
      );
    });
  },

  render() {
    if (!this.data || !this.body) return;

    for (const tab of Object.keys(TABLES)) {
      const count = $("cnt-" + tab);

      if (count) {
        count.textContent = this.rows(tab).length;
      }
    }

    const config = TABLES[this.tab];

    if (!config) return;

    const rows = this.rows(this.tab);

    const search = Admin.searchInput?.value
      .trim()
      .toLowerCase() || "";

    const filteredRows = rows.filter(record => {
      if (!search) return true;

      return Object.values(record).some(value =>
        String(value ?? "").toLowerCase().includes(search)
      );
    });

    const table = el("table", "dbtable");

    const thead = el("thead");
    const headerRow = el("tr");

    config.cols.forEach(([, label]) => {
      headerRow.append(el("th", null, label));
    });

    const editableCatalog = [
      "servicios",
      "cursos",
      "convocatorias"
    ].includes(this.tab);

    if (Admin.autorizado && editableCatalog) {
      headerRow.append(el("th", null, "Acciones"));
    }

    thead.append(headerRow);
    table.append(thead);

    const tbody = el("tbody");
    const seen = new Map();

    filteredRows.forEach(record => {
      const row = el("tr");

      const id = config.key
        ? `${this.tab}:${record[config.key]}`
        : null;

      const signature = JSON.stringify(record);

      if (id) {
        seen.set(id, signature);

        if (
          this.prev.has(id) &&
          this.prev.get(id) !== signature
        ) {
          row.classList.add("changed");
        }
      }

      config.cols.forEach(([column]) => {
        let value = record[column];

        if (column === "vigente") {
          value = value ? "Sí" : "No";
        }

        else if (column === "hora") {
          value = fmtTime(value);
        }

        else if (column === "argumentos") {
          value = value && Object.keys(value).length
            ? Object.entries(value)
              .map(([key, item]) => `${key}: ${item}`)
              .join(", ")
            : "—";
        }

        else if (column === "fecha_inicio") {
          value = fmtDate(value);
        }

        else if (column === "creada_en" || column === "actualizada_en" || column === "creado_en") {
          value = formatHistoryDate(value);
        }

        else if (column === "agente") {
          value = AGENTS[value]?.name || value;
        }

        else if (column === "tipo") {
          value = value === "user" ? "Usuario" : "Asistente";
        }

        else if (column === "herramientas") {
          value = Array.isArray(value) && value.length
            ? value.join(", ")
            : "—";
        }

        else if (column === "contenido") {
          const text = String(value ?? "");
          value = text.length > 240 ? `${text.slice(0, 240)}…` : text;
        }

        else if (column.startsWith("precio")) {
          value = fmtMoney(value);
        }

        const cell = el(
          "td",
          /precio|filas|cupos|horas|total_mensajes|conversacion_id/.test(column)
            ? "num"
            : null,
          value ?? "—"
        );

        if (column === "estado") {
          cell.classList.add(
            `st-${String(value).replace(/\s/g, "-")}`
          );
        }

        row.append(cell);
      });

      if (Admin.autorizado && editableCatalog) {
        const actions = el("td", "row-actions");

        const edit = el(
          "button",
          "table-action",
          "✏️ Editar"
        );

        edit.type = "button";

        edit.addEventListener("click", () => {
          const recordForEdit = { ...record };

          if (this.tab === "convocatorias") {
            recordForEdit.curso_id =
              record.curso_id ?? recordForEdit.curso_id;
          }

          Admin.openForm(this.tab, recordForEdit);
        });

        const remove = el(
          "button",
          "table-action danger",
          "🗑 Eliminar"
        );

        remove.type = "button";

        remove.addEventListener("click", () => {
          const name =
            record.nombre ||
            record.curso ||
            record.codigo ||
            `registro ${record.id}`;

          Admin.deleteRecord(
            this.tab,
            record.id,
            name
          );
        });

        actions.append(edit, remove);
        row.append(actions);
      }

      tbody.append(row);
    });

    this.prev = new Map([
      ...[...this.prev].filter(
        ([key]) => !key.startsWith(this.tab + ":")
      ),
      ...seen
    ]);

    table.append(tbody);

    const wrapper = el("div", "dbscroll");

    if (!filteredRows.length) {
      wrapper.append(
        el(
          "p",
          "dbempty",
          search
            ? "No se encontraron registros que coincidan con tu búsqueda."
            : this.tab === "consultas"
              ? "Aún no hay consultas. Pregunta un precio o un cupo al Asistente Comercial y aparecerá aquí."
              : this.tab === "conversaciones"
                ? "Aún no hay conversaciones registradas."
                : this.tab === "mensajes"
                  ? "Aún no hay mensajes registrados."
                  : "No hay registros disponibles."
        )
      );
    } else {
      wrapper.append(table);
    }

    this.body.replaceChildren(wrapper);
  },

  open() {
    if (!this.modal) return;

    this.modal.hidden = false;

    document.body.classList.add("modal-open");

    this.setStatus("Conectando…", true);

    this.prev.clear();

    this.load();

    this.schedule();
  },

  close() {
    if (!this.modal) return;

    this.modal.hidden = true;

    document.body.classList.remove("modal-open");

    this.schedule();
  },

  schedule() {
    clearInterval(this.timer);

    this.timer = null;

    const live = $("dbLive");

    if (
      this.modal &&
      !this.modal.hidden &&
      live?.checked
    ) {
      this.timer = setInterval(() => {
        this.load();
      }, 4000);
    }
  }
};


/* ============================================================
   16. EVENTOS DEL PANEL DE BASE DE DATOS
   ============================================================ */

document.querySelectorAll("[data-open-db]").forEach(button => {
  button.addEventListener("click", () => DB.open());
});

document.querySelectorAll("[data-close-db]").forEach(button => {
  button.addEventListener("click", () => DB.close());
});

document.addEventListener("keydown", event => {
  if (
    event.key === "Escape" &&
    DB.modal &&
    !DB.modal.hidden
  ) {
    DB.close();
  }
});

$("dbRefresh")?.addEventListener("click", () => {
  DB.load();
});

$("dbLive")?.addEventListener("change", () => {
  DB.schedule();
});

$("dbTabs")?.addEventListener("click", event => {
  const button = event.target.closest(".dbtab");

  if (!button) return;

  DB.tab = button.dataset.tab;

  DB.updateActiveTab();

  DB.render();
});


/* ============================================================
   17. EVENTOS DE ADMINISTRACIÓN
   ============================================================ */

$("adminAccessBtn")?.addEventListener("click", () => {
  Admin.verify();
});

$("adminLogoutBtn")?.addEventListener("click", () => {
  Admin.logout();
});

Admin.tokenInput?.addEventListener("keydown", event => {
  if (event.key === "Enter") {
    event.preventDefault();
    Admin.verify();
  }
});

document.querySelectorAll("[data-create]").forEach(button => {
  button.addEventListener("click", () => {
    const tipo = button.dataset.create;

    if (!TABLES[tipo] || tipo === "consultas") return;

    Admin.openForm(tipo);
  });
});

Admin.searchInput?.addEventListener("input", () => {
  DB.render();
});


/* ============================================================
   18. INICIALIZACIÓN
   ============================================================ */

Admin.updateControls();

// Crear la interfaz del historial.
createHistoryUI();

// Mostrar el agente comercial inicialmente.
renderAgent();

// Cargar el historial del agente inicial.
loadConversations("agente1");

// Cargar tarifas, cursos y datos de la base.
DB.load();

console.log("CODAINI: aplicación inicializada correctamente.");
