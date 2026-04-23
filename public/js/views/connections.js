// =========================================================
// views/connections.js — provider connection management UI
// =========================================================
import { api } from "../api.js";
import { toast, el } from "../util.js";

// Connection type -> field set
const FIELD_DEFS = {
  openai: [
    ["base_url", "Base URL", "https://api.openai.com/v1", "text"],
    ["api_key",  "API Key",  "sk-...",                    "password"],
    ["default_model", "默认模型", "gpt-4o-mini",             "text"],
  ],
  deepseek: [
    ["base_url", "Base URL", "https://api.deepseek.com/v1", "text"],
    ["api_key",  "API Key",  "sk-...",                      "password"],
    ["default_model", "默认模型", "deepseek-chat",            "text"],
  ],
  anthropic: [
    ["base_url", "Base URL", "https://api.anthropic.com/v1", "text"],
    ["api_key",  "API Key",  "sk-ant-...",                   "password"],
    ["default_model", "默认模型", "claude-3-5-sonnet-latest",  "text"],
    ["extra.api_version", "API 版本", "2023-06-01",           "text"],
  ],
  google: [
    ["base_url", "Base URL", "https://generativelanguage.googleapis.com/v1beta", "text"],
    ["api_key",  "API Key",  "AIza...",                    "password"],
    ["default_model", "默认模型", "gemini-2.0-flash",         "text"],
  ],
  agui: [
    ["base_url", "Base URL", "http://knot.woa.com", "text"],
    ["api_key",  "Knot Token", "x-knot-api-token",  "password"],
    ["extra.knot_user",      "企微英文名",         "如 carloszhou", "text"],
    ["extra.agent_id",       "Agent ID",           "AG-UI 智能体 ID", "text"],
    ["extra.workspace_uuid", "Workspace UUID (可选)", "agent_client_uuid", "text"],
    ["default_model", "默认模型", "deepseek-v3.1",   "text"],
  ],
  custom_openai: [
    ["base_url", "Base URL", "http://127.0.0.1:11434/v1 (Ollama) 等", "text"],
    ["api_key",  "API Key (可留空)", "",                                "password"],
    ["default_model", "默认模型", "llama3.1",                          "text"],
  ],
};

const HINTS = {
  openai: "适配 OpenAI 官方 API，或者任何兼容的服务（Groq / Together / Moonshot 等）。",
  deepseek: "DeepSeek 官方 API。deepseek-reasoner 支持返回思维链，会自动展示。",
  anthropic: "Claude messages API。为开启 thinking 流，选择支持 extended thinking 的模型。",
  google: "Google AI Studio Gemini API（非 Vertex）。thinking 会以独立片段流回。",
  agui: "腾讯内部 AG-UI 协议。除 Token 外还需填 Agent ID 和 企微英文名。",
  custom_openai: "本地 Ollama（<code>http://127.0.0.1:11434/v1</code>）/ LM Studio / vLLM 等任意兼容端点。",
};

let _providerTypes = [];
let _connections = [];
let _activeId = null;
let _editingId = null;       // currently selected in the right pane (id or "__new__<type>")
let _editingBuf = null;      // working draft

// ---------------------------------------------------------------

function getField(obj, path) {
  return path.split(".").reduce((o, k) => (o || {})[k], obj);
}
function setField(obj, path, val) {
  const parts = path.split(".");
  let cur = obj;
  for (let i = 0; i < parts.length - 1; i++) {
    cur[parts[i]] = cur[parts[i]] || {};
    cur = cur[parts[i]];
  }
  cur[parts[parts.length - 1]] = val;
}

// ---------------------------------------------------------------
// Public API
// ---------------------------------------------------------------
export async function openConnectionsModal() {
  const modal = document.getElementById("modal-conn");
  modal.classList.add("open");
  await refreshAll();
}

export function closeConnectionsModal() {
  document.getElementById("modal-conn").classList.remove("open");
}

export async function refreshAll() {
  if (!_providerTypes.length) {
    const { types } = await api.providerTypes();
    _providerTypes = types;
    renderTypeList();
  }
  const { connections, active_id } = await api.listConnections();
  _connections = connections || [];
  _activeId = active_id;
  renderConnList();
  renderEditor();
}

// ---------------------------------------------------------------
// Rendering
// ---------------------------------------------------------------
function renderTypeList() {
  const container = document.getElementById("conn-types");
  container.innerHTML = `<div class="conn-type-title">➕ 新建连接（选择协议类型）</div>`;
  _providerTypes.forEach(t => {
    const row = el("div", { class: "conn-type-item" });
    row.innerHTML = `<span class="icon">${t.icon}</span>
                     <span>${t.label}</span>`;
    row.addEventListener("click", () => beginNewConnection(t.type));
    container.appendChild(row);
  });
}

function renderConnList() {
  const container = document.getElementById("conn-list");
  container.innerHTML = "";
  if (!_connections.length) {
    container.innerHTML = `<div class="session-empty" style="padding:12px">
      还没有连接<br>从下面选一个类型新建 →</div>`;
    return;
  }
  _connections.forEach(c => {
    const meta = _providerTypes.find(t => t.type === c.type);
    const row = el("div", { class: "conn-item" + (c.id === _editingId ? " active" : "") });
    const badge = c.id === _activeId ? `<span class="conn-item-badge">active</span>` : "";
    row.innerHTML = `
      <div class="conn-item-name">${escapeHtml(c.name)} ${badge}</div>
      <div class="conn-item-type">${meta ? meta.icon + " " + meta.label : c.type}
        · ${escapeHtml(c.default_model || "(no model)")}</div>`;
    row.addEventListener("click", () => selectForEdit(c.id));
    container.appendChild(row);
  });
}

function beginNewConnection(type) {
  _editingId = "__new__" + type;
  const meta = _providerTypes.find(t => t.type === type);
  _editingBuf = {
    id: "",
    name: (meta ? meta.label : type) + " (新建)",
    type,
    base_url: "",
    api_key: "",
    default_model: "",
    extra: {},
  };
  document.querySelectorAll(".conn-item.active")
    .forEach(n => n.classList.remove("active"));
  renderEditor();
}

function selectForEdit(id) {
  const c = _connections.find(x => x.id === id);
  if (!c) return;
  _editingId = id;
  _editingBuf = {
    id: c.id,
    name: c.name,
    type: c.type,
    base_url: c.base_url || "",
    api_key: "",   // never ship existing key back — user leaves blank to keep it
    default_model: c.default_model || "",
    extra: JSON.parse(JSON.stringify(c.extra || {})),
    _has_api_key: !!c.has_api_key,
  };
  renderConnList();
  renderEditor();
}

function renderEditor() {
  const pane = document.getElementById("conn-form");
  if (!_editingBuf) {
    pane.innerHTML = `<div class="conn-form-placeholder">
      选择左边某个连接进行编辑<br>
      或从下面 <b>新建连接</b> 里选择一个协议类型来添加新的 LLM 连接。
    </div>`;
    return;
  }
  const buf = _editingBuf;
  const fieldSpec = FIELD_DEFS[buf.type] || [];
  const typeMeta = _providerTypes.find(t => t.type === buf.type);

  pane.innerHTML = `
    <div class="conn-form-hint">
      ${typeMeta ? typeMeta.icon + " <b>" + escapeHtml(typeMeta.label) + "</b> — " : ""}
      ${HINTS[buf.type] || ""}
    </div>

    <div class="conn-form-row">
      <label>连接名称 <small>仅本机可见</small></label>
      <input id="f-name" type="text" value="${escapeAttr(buf.name)}" />
    </div>

    ${fieldSpec.map(([path, label, placeholder, kind]) => {
      const v = getField(buf, path) ?? "";
      const extra = (path === "api_key" && buf._has_api_key && !v)
        ? "<small style='color:var(--success)'>已保存（留空表示不修改）</small>" : "";
      return `
        <div class="conn-form-row">
          <label>${escapeHtml(label)} ${extra}</label>
          <input data-path="${path}" type="${kind}"
                 placeholder="${escapeAttr(placeholder)}"
                 value="${escapeAttr(v)}" />
        </div>`;
    }).join("")}

    <div id="conn-test-result"></div>

    <div class="conn-form-actions">
      <div>
        ${buf.id ? `<button class="btn ghost danger small" id="btn-del-conn">
          <i class="fa-solid fa-trash"></i> 删除</button>` : ""}
      </div>
      <div style="display:flex;gap:8px">
        <button class="btn ghost" id="btn-test-conn">
          <i class="fa-solid fa-plug-circle-check"></i> 测试</button>
        <button class="btn primary" id="btn-save-conn">
          <i class="fa-solid fa-floppy-disk"></i> 保存</button>
        ${buf.id && buf.id !== _activeId ? `
          <button class="btn ghost" id="btn-activate-conn">设为默认</button>` : ""}
      </div>
    </div>
  `;

  pane.querySelectorAll("input[data-path]").forEach(inp => {
    inp.addEventListener("input", () => {
      setField(_editingBuf, inp.dataset.path, inp.value);
    });
  });
  pane.querySelector("#f-name").addEventListener("input", e => {
    _editingBuf.name = e.target.value;
  });
  pane.querySelector("#btn-save-conn")?.addEventListener("click", handleSave);
  pane.querySelector("#btn-del-conn")?.addEventListener("click", handleDelete);
  pane.querySelector("#btn-test-conn")?.addEventListener("click", handleTest);
  pane.querySelector("#btn-activate-conn")?.addEventListener("click", handleActivate);
}

// ---------------------------------------------------------------
// Actions
// ---------------------------------------------------------------
async function handleSave() {
  const buf = _editingBuf;
  if (!buf) return;
  if (!buf.name?.trim()) { toast("请先填写连接名称", "error"); return; }
  const payload = {
    id: buf.id || undefined,
    name: buf.name.trim(),
    type: buf.type,
    base_url: buf.base_url,
    api_key: buf.api_key,    // empty -> server keeps previous
    default_model: buf.default_model,
    extra: buf.extra || {},
  };
  try {
    const res = await api.saveConnection(payload);
    toast("已保存连接", "success");
    _editingId = res.connection.id;
    await refreshAll();
    selectForEdit(res.connection.id);
    // Broadcast so the chat view can refresh its selectors
    document.dispatchEvent(new CustomEvent("connections:changed"));
  } catch (e) {
    toast("保存失败：" + e.message, "error");
  }
}

async function handleDelete() {
  if (!_editingBuf?.id) return;
  if (!confirm(`确定删除连接「${_editingBuf.name}」？`)) return;
  await api.deleteConnection(_editingBuf.id);
  toast("已删除");
  _editingId = null;
  _editingBuf = null;
  await refreshAll();
  document.dispatchEvent(new CustomEvent("connections:changed"));
}

async function handleActivate() {
  if (!_editingBuf?.id) return;
  await api.activateConnection(_editingBuf.id);
  toast("已设为默认连接", "success");
  await refreshAll();
  document.dispatchEvent(new CustomEvent("connections:changed"));
}

async function handleTest() {
  const buf = _editingBuf;
  const box = document.getElementById("conn-test-result");
  if (!buf?.id) {
    // Need to save first so we have an id + encrypted key
    box.className = "conn-test-result fail";
    box.textContent = "请先保存后再测试。";
    return;
  }
  box.className = "conn-test-result";
  box.textContent = "正在测试...";
  try {
    const r = await api.testConnection(buf.id);
    if (r.ok) {
      box.className = "conn-test-result ok";
      const modelList = (r.models || []).slice(0, 10)
        .map(m => `<code>${escapeHtml(m.id)}</code>`).join(" ");
      box.innerHTML = `✓ ${escapeHtml(r.message || "连接可用")}<br>
        <small>${r.models?.length || 0} 个模型可见${modelList ? "：" + modelList : ""}</small>`;
    } else {
      box.className = "conn-test-result fail";
      box.textContent = "✗ " + (r.message || "连接失败");
    }
  } catch (e) {
    box.className = "conn-test-result fail";
    box.textContent = "✗ " + e.message;
  }
}

// ---------------------------------------------------------------
// tiny utils (local to this view)
// ---------------------------------------------------------------
function escapeHtml(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}
function escapeAttr(s) {
  return escapeHtml(s).replace(/"/g, "&quot;");
}
