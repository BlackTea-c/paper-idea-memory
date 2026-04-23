// =========================================================
// views/chat.js — chat view: sessions, streaming, markdown
// =========================================================
import { api, streamChat } from "../api.js";
import { el, toast, escapeHtml, fmtTime, debounce } from "../util.js";

const state = {
  sessions: [],
  connections: [],
  activeConnId: null,
  presets: [],
  currentSession: null,    // { id, title, model, connection_id, preset_id, temperature, messages }
  streaming: null,         // AbortController
};

const persistTitle = debounce(() => saveCurrent(), 500);

// ---------------------------------------------------------------
// Init
// ---------------------------------------------------------------
export async function initChatView() {
  wireEvents();
  await Promise.all([refreshConnections(), refreshPresets(), refreshSessions()]);
  if (!state.currentSession) {
    newSession();
  }
  document.addEventListener("connections:changed", () => refreshConnections());
}

function wireEvents() {
  document.getElementById("btn-new-chat").addEventListener("click", newSession);
  document.getElementById("btn-clear-chat").addEventListener("click", clearCurrent);
  document.getElementById("btn-send").addEventListener("click", sendCurrent);
  const input = document.getElementById("chat-input");
  input.addEventListener("keydown", (e) => {
    if ((e.metaKey || e.ctrlKey) && e.key === "Enter") { e.preventDefault(); sendCurrent(); }
  });
  input.addEventListener("input", autoResize);

  document.getElementById("chat-title-input").addEventListener("input", e => {
    if (state.currentSession) {
      state.currentSession.title = e.target.value;
      persistTitle();
    }
  });

  document.getElementById("sel-connection").addEventListener("change", e => {
    if (state.currentSession) state.currentSession.connection_id = e.target.value;
    refreshModelListForSelectedConn();
    saveCurrent();
  });
  document.getElementById("sel-model").addEventListener("change", e => {
    if (state.currentSession) state.currentSession.model = e.target.value;
    saveCurrent();
  });
  document.getElementById("sel-preset").addEventListener("change", e => {
    if (state.currentSession) state.currentSession.preset_id = e.target.value;
    saveCurrent();
  });
  document.getElementById("inp-temp").addEventListener("input", e => {
    document.getElementById("lbl-temp").textContent = Number(e.target.value).toFixed(2);
    if (state.currentSession) state.currentSession.temperature = Number(e.target.value);
  });
  document.getElementById("inp-temp").addEventListener("change", saveCurrent);

  // Sample chips
  document.querySelectorAll(".chat-empty-samples .chip").forEach(btn => {
    btn.addEventListener("click", () => {
      const text = btn.dataset.sample || "";
      document.getElementById("chat-input").value = text;
      autoResize();
      document.getElementById("chat-input").focus();
    });
  });
}

// ---------------------------------------------------------------
// Data refresh
// ---------------------------------------------------------------
async function refreshConnections() {
  try {
    const res = await api.listConnections();
    state.connections = res.connections || [];
    state.activeConnId = res.active_id;
  } catch {
    state.connections = [];
  }
  renderConnSelector();
  renderActiveConnFooter();
  refreshModelListForSelectedConn();
}

async function refreshPresets() {
  try {
    const res = await api.getPresets();
    state.presets = res.presets || [];
  } catch {
    state.presets = [];
  }
  renderPresetSelector();
}

async function refreshSessions() {
  try {
    const res = await api.listSessions();
    state.sessions = res.sessions || [];
  } catch {
    state.sessions = [];
  }
  renderSessionList();
}

function renderConnSelector() {
  const sel = document.getElementById("sel-connection");
  sel.innerHTML = "";
  if (!state.connections.length) {
    sel.innerHTML = `<option value="">(未配置，点右上角 🔌)</option>`;
    return;
  }
  state.connections.forEach(c => {
    const o = document.createElement("option");
    o.value = c.id;
    o.textContent = c.name + " · " + c.type;
    sel.appendChild(o);
  });
  const cur = state.currentSession?.connection_id;
  sel.value = cur && state.connections.some(c => c.id === cur)
    ? cur
    : (state.activeConnId || state.connections[0].id);
  if (state.currentSession) state.currentSession.connection_id = sel.value;
}

function renderPresetSelector() {
  const sel = document.getElementById("sel-preset");
  sel.innerHTML = `<option value="">（无 system 提示）</option>`;
  state.presets.forEach(p => {
    const o = document.createElement("option");
    o.value = p.id;
    o.textContent = p.name;
    sel.appendChild(o);
  });
  if (state.currentSession?.preset_id) sel.value = state.currentSession.preset_id;
}

async function refreshModelListForSelectedConn() {
  const sel = document.getElementById("sel-model");
  const connId = document.getElementById("sel-connection").value;
  if (!connId) { sel.innerHTML = `<option value="">(无连接)</option>`; return; }
  sel.innerHTML = `<option value="">加载中...</option>`;
  try {
    const r = await api.listModels(connId);
    const list = r.models && r.models.length
      ? r.models
      : [{ id: r.default_model || "", name: r.default_model || "(默认)" }];
    sel.innerHTML = "";
    list.forEach(m => {
      const o = document.createElement("option");
      o.value = m.id;
      o.textContent = m.name || m.id;
      sel.appendChild(o);
    });
    const wanted = state.currentSession?.model || r.default_model;
    if (wanted && list.some(m => m.id === wanted)) sel.value = wanted;
    if (state.currentSession) state.currentSession.model = sel.value;
  } catch {
    sel.innerHTML = `<option value="">(加载失败)</option>`;
  }
}

function renderActiveConnFooter() {
  const el = document.getElementById("active-conn");
  const cur = state.connections.find(c => c.id === state.activeConnId);
  if (cur) {
    el.className = "active-conn ok";
    el.innerHTML = `<i class="fa-solid fa-plug-circle-check"></i>
      <span>${escapeHtml(cur.name)} · ${escapeHtml(cur.default_model || cur.type)}</span>`;
  } else {
    el.className = "active-conn";
    el.innerHTML = `<i class="fa-solid fa-plug-circle-xmark"></i><span>未配置连接</span>`;
  }
}

// ---------------------------------------------------------------
// Session management
// ---------------------------------------------------------------
function renderSessionList() {
  const box = document.getElementById("session-list");
  if (!state.sessions.length) {
    box.innerHTML = `<div class="session-empty">还没有会话<br>点上方 <b>新建会话</b> 开始</div>`;
    return;
  }
  box.innerHTML = "";
  state.sessions.forEach(s => {
    const row = el("div", {
      class: "session-item" + (state.currentSession?.id === s.id ? " active" : ""),
    });
    row.innerHTML = `
      <div style="flex:1;overflow:hidden">
        <div class="session-item-title">${escapeHtml(s.title || "未命名")}</div>
        <div class="session-item-meta">${s.message_count || 0} 条 · ${fmtTime(s.updated_at)}</div>
      </div>
      <button class="session-item-del" title="删除">
        <i class="fa-solid fa-xmark"></i></button>`;
    row.addEventListener("click", e => {
      if (e.target.closest(".session-item-del")) return;
      openSession(s.id);
    });
    row.querySelector(".session-item-del").addEventListener("click", async (e) => {
      e.stopPropagation();
      if (!confirm("删除这个会话？")) return;
      await api.deleteSession(s.id);
      if (state.currentSession?.id === s.id) newSession();
      await refreshSessions();
    });
    box.appendChild(row);
  });
}

async function openSession(id) {
  try {
    state.currentSession = await api.getSession(id);
  } catch (e) {
    toast("加载会话失败：" + e.message, "error");
    return;
  }
  applyCurrentToUi();
  renderSessionList();
}

function newSession() {
  state.currentSession = {
    id: "",
    title: "新会话",
    connection_id: state.activeConnId || state.connections[0]?.id || "",
    model: "",
    preset_id: "",
    temperature: 0.7,
    messages: [],
  };
  applyCurrentToUi();
  renderSessionList();
}

function applyCurrentToUi() {
  const s = state.currentSession;
  document.getElementById("chat-title-input").value = s.title || "";
  document.getElementById("sel-connection").value = s.connection_id || state.activeConnId || "";
  document.getElementById("sel-preset").value = s.preset_id || "";
  document.getElementById("inp-temp").value = s.temperature ?? 0.7;
  document.getElementById("lbl-temp").textContent = Number(s.temperature ?? 0.7).toFixed(2);
  refreshModelListForSelectedConn();
  renderMessages();
}

async function saveCurrent() {
  const s = state.currentSession;
  if (!s) return;
  // Persist only if at least one message exists, or it's a renamed empty.
  try {
    const res = await api.saveSession(s);
    s.id = res.session.id;
    s.created_at = res.session.created_at;
    s.updated_at = res.session.updated_at;
    await refreshSessions();
  } catch (e) {
    // silent; UI stays responsive
    console.warn("[chat] save session failed:", e);
  }
}

function clearCurrent() {
  if (!state.currentSession) return;
  if (!state.currentSession.messages?.length) return;
  if (!confirm("清空当前会话的所有消息？")) return;
  state.currentSession.messages = [];
  renderMessages();
  saveCurrent();
}

// ---------------------------------------------------------------
// Rendering messages
// ---------------------------------------------------------------
function renderMessages() {
  const stream = document.getElementById("chat-stream");
  const s = state.currentSession;
  if (!s || !s.messages?.length) {
    stream.innerHTML = document.getElementById("chat-empty")?.outerHTML || "";
    // Re-wire chip click after innerHTML replace
    document.querySelectorAll(".chat-empty-samples .chip").forEach(btn => {
      btn.addEventListener("click", () => {
        document.getElementById("chat-input").value = btn.dataset.sample || "";
        document.getElementById("chat-input").focus();
      });
    });
    return;
  }
  stream.innerHTML = "";
  s.messages.forEach(m => stream.appendChild(renderBubble(m)));
  stream.scrollTop = stream.scrollHeight;
}

function renderBubble(m) {
  const wrap = el("div", { class: "msg " + (m.role === "user" ? "user" : "assistant") });

  const avatar = el("div", { class: "msg-avatar" },
    m.role === "user" ? "U" : "🤖");

  const bubble = el("div", { class: "msg-bubble" });
  if (m.thinking) {
    const tbox = el("div", { class: "msg-thinking collapsed" });
    tbox.innerHTML = `
      <div class="msg-thinking-title"><i class="fa-solid fa-chevron-down"></i> 思考过程</div>
      <div class="msg-thinking-body">${escapeHtml(m.thinking)}</div>`;
    tbox.querySelector(".msg-thinking-title").addEventListener("click", () => {
      tbox.classList.toggle("collapsed");
    });
    bubble.appendChild(tbox);
  }
  const contentNode = el("div", { class: "msg-content" });
  contentNode.innerHTML = renderMarkdown(m.content || "");
  bubble.appendChild(contentNode);

  if (m.role === "assistant") {
    const actions = el("div", { class: "msg-actions" });
    actions.innerHTML = `
      <button class="msg-action" data-act="copy"><i class="fa-solid fa-copy"></i> 复制</button>
      <button class="msg-action" data-act="regen"><i class="fa-solid fa-rotate"></i> 重新生成</button>`;
    actions.querySelector('[data-act="copy"]').addEventListener("click", () => {
      navigator.clipboard.writeText(m.content || "");
      toast("已复制", "success");
    });
    actions.querySelector('[data-act="regen"]').addEventListener("click", () => regenerate(m));
    bubble.appendChild(actions);
  }

  wrap.appendChild(avatar);
  wrap.appendChild(bubble);
  return wrap;
}

function renderMarkdown(src) {
  try {
    return window.marked.parse(src, { breaks: true, gfm: true });
  } catch {
    return escapeHtml(src).replace(/\n/g, "<br>");
  }
}

// ---------------------------------------------------------------
// Send / stream
// ---------------------------------------------------------------
function autoResize() {
  const t = document.getElementById("chat-input");
  t.style.height = "auto";
  t.style.height = Math.min(t.scrollHeight, 240) + "px";
}

async function sendCurrent() {
  const input = document.getElementById("chat-input");
  const text = input.value.trim();
  if (!text) return;
  if (state.streaming) {
    toast("请先等待当前回答完成", "error");
    return;
  }
  if (!state.currentSession) newSession();

  state.currentSession.messages.push({ role: "user", content: text });
  input.value = "";
  autoResize();
  renderMessages();

  // placeholder assistant bubble for streaming
  const asst = { role: "assistant", content: "", thinking: "" };
  state.currentSession.messages.push(asst);
  const stream = document.getElementById("chat-stream");
  const bubble = renderBubble(asst);
  bubble.querySelector(".msg-bubble").classList.add("streaming");
  stream.appendChild(bubble);
  stream.scrollTop = stream.scrollHeight;

  const systemText = getSystemFromPreset(state.currentSession.preset_id);

  try {
    state.streaming = await streamChat({
      connection_id: state.currentSession.connection_id,
      model: state.currentSession.model,
      temperature: state.currentSession.temperature ?? 0.7,
      system: systemText,
      messages: state.currentSession.messages
        .filter(m => m.role !== "assistant" || m.content)
        .slice(0, -1)  // exclude the empty placeholder
        .map(m => ({ role: m.role, content: m.content })),
    }, {
      onText: ({ delta }) => {
        asst.content += delta;
        updateBubble(bubble, asst);
      },
      onThinking: ({ delta }) => {
        asst.thinking += delta;
        updateBubble(bubble, asst);
      },
      onError: ({ message }) => {
        asst.content = (asst.content || "") + "\n\n**❌ " + message + "**";
        bubble.classList.add("error");
        updateBubble(bubble, asst);
      },
      onDone: () => {
        bubble.querySelector(".msg-bubble")?.classList.remove("streaming");
        state.streaming = null;
        // auto-title on first exchange
        if ((!state.currentSession.title || state.currentSession.title === "新会话")
            && state.currentSession.messages.length >= 2) {
          const raw = state.currentSession.messages[0].content || "";
          state.currentSession.title = raw.slice(0, 24) + (raw.length > 24 ? "…" : "");
          document.getElementById("chat-title-input").value = state.currentSession.title;
        }
        saveCurrent();
      },
    });
  } catch (e) {
    asst.content = "\n\n**❌ " + e.message + "**";
    bubble.classList.add("error");
    updateBubble(bubble, asst);
    state.streaming = null;
  }
}

function updateBubble(wrapEl, m) {
  const body = wrapEl.querySelector(".msg-content");
  if (body) body.innerHTML = renderMarkdown(m.content || "");
  if (m.thinking) {
    let tbox = wrapEl.querySelector(".msg-thinking");
    if (!tbox) {
      tbox = el("div", { class: "msg-thinking" });
      tbox.innerHTML = `
        <div class="msg-thinking-title"><i class="fa-solid fa-chevron-down"></i> 思考过程</div>
        <div class="msg-thinking-body"></div>`;
      tbox.querySelector(".msg-thinking-title").addEventListener("click", () => {
        tbox.classList.toggle("collapsed");
      });
      wrapEl.querySelector(".msg-bubble").insertBefore(tbox, body);
    }
    tbox.querySelector(".msg-thinking-body").textContent = m.thinking;
  }
  const stream = document.getElementById("chat-stream");
  stream.scrollTop = stream.scrollHeight;
}

async function regenerate(assistantMsg) {
  const s = state.currentSession;
  if (!s) return;
  const idx = s.messages.indexOf(assistantMsg);
  if (idx < 0) return;
  // Drop this reply and everything after, then resend last user turn.
  s.messages = s.messages.slice(0, idx);
  const lastUser = [...s.messages].reverse().find(m => m.role === "user");
  if (!lastUser) return;
  renderMessages();
  // Put the user text back into the input? No — resend directly.
  document.getElementById("chat-input").value = lastUser.content;
  // Remove the duplicate user turn we just left at the end of history.
  s.messages = s.messages.slice(0, s.messages.lastIndexOf(lastUser));
  renderMessages();
  await sendCurrent();
}

function getSystemFromPreset(presetId) {
  if (!presetId) return null;
  const p = state.presets.find(x => x.id === presetId);
  return p?.system || null;
}
