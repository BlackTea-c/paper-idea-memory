// =========================================================
// api.js — thin fetch wrapper for all /api/* endpoints
// =========================================================

async function _req(method, url, body) {
  const opts = {
    method,
    headers: { "Content-Type": "application/json" },
  };
  if (body !== undefined) opts.body = JSON.stringify(body);
  const resp = await fetch(url, opts);
  const text = await resp.text();
  let data;
  try { data = text ? JSON.parse(text) : {}; } catch { data = { raw: text }; }
  if (!resp.ok) {
    const msg = (data && data.error) || `HTTP ${resp.status}`;
    const err = new Error(msg);
    err.status = resp.status;
    err.data = data;
    throw err;
  }
  return data;
}

export const api = {
  // ---- providers / connections ----------------------------------------
  providerTypes: () => _req("GET", "/api/providers/types"),
  listConnections: () => _req("GET", "/api/providers/connections"),
  saveConnection: (conn) => _req("POST", "/api/providers/connections", conn),
  deleteConnection: (id) => _req("DELETE", `/api/providers/connections/${id}`),
  activateConnection: (id) => _req("POST", `/api/providers/connections/${id}/activate`),
  testConnection: (id) => _req("POST", `/api/providers/connections/${id}/test`),
  listModels: (id) => _req("GET", `/api/providers/connections/${id}/models`),

  // ---- chat sessions ---------------------------------------------------
  listSessions: () => _req("GET", "/api/chat/sessions"),
  getSession: (id) => _req("GET", `/api/chat/sessions/${id}`),
  saveSession: (session) => _req("POST", "/api/chat/sessions", session),
  deleteSession: (id) => _req("DELETE", `/api/chat/sessions/${id}`),

  // ---- items (Phase 2-ready, already mounted) --------------------------
  stats: () => _req("GET", "/api/stats"),
  listItems: (params = {}) => {
    const qs = new URLSearchParams(params).toString();
    return _req("GET", `/api/items${qs ? "?" + qs : ""}`);
  },
  getItem: (id) => _req("GET", `/api/items/${id}`),
  saveItem: (item) => _req("POST", "/api/items", item),
  deleteItem: (id) => _req("DELETE", `/api/items/${id}`),

  // ---- prefs & presets --------------------------------------------------
  getPrefs: () => _req("GET", "/api/prefs"),
  savePrefs: (prefs) => _req("POST", "/api/prefs", prefs),
  getPresets: () => _req("GET", "/api/presets"),
  savePreset: (preset) => _req("POST", "/api/presets", preset),
  deletePreset: (id) => _req("DELETE", `/api/presets/${id}`),
};

/**
 * Stream chat via SSE (handwritten parser over fetch ReadableStream so we can
 * inspect the raw event lines — `EventSource` can't POST a JSON body).
 *
 * `handlers` = { onInit, onText, onThinking, onStatus, onError, onDone }
 * returns an AbortController so the caller can cancel.
 */
export async function streamChat(body, handlers = {}) {
  const ctrl = new AbortController();

  const resp = await fetch("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal: ctrl.signal,
  });

  if (!resp.ok || !resp.body) {
    let errText = `HTTP ${resp.status}`;
    try { errText = (await resp.json()).error || errText; } catch {}
    handlers.onError?.({ message: errText });
    handlers.onDone?.({});
    return ctrl;
  }

  const reader = resp.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buf = "";
  let curEvent = "message";

  function dispatch(eventName, dataStr) {
    let data = {};
    try { data = dataStr ? JSON.parse(dataStr) : {}; } catch { data = { raw: dataStr }; }
    switch (eventName) {
      case "init":     handlers.onInit?.(data); break;
      case "text":     handlers.onText?.(data); break;
      case "thinking": handlers.onThinking?.(data); break;
      case "status":   handlers.onStatus?.(data); break;
      case "error":    handlers.onError?.(data); break;
      case "done":     handlers.onDone?.(data); break;
      default: /* ignore */
    }
  }

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += decoder.decode(value, { stream: true });
      // SSE frames are separated by \n\n
      let idx;
      while ((idx = buf.indexOf("\n\n")) >= 0) {
        const frame = buf.slice(0, idx);
        buf = buf.slice(idx + 2);
        let eventName = "message";
        const dataParts = [];
        for (const line of frame.split("\n")) {
          if (line.startsWith("event:")) eventName = line.slice(6).trim();
          else if (line.startsWith("data:")) dataParts.push(line.slice(5).trim());
        }
        dispatch(eventName, dataParts.join("\n"));
      }
    }
  } catch (e) {
    if (e.name !== "AbortError") {
      handlers.onError?.({ message: String(e) });
    }
  } finally {
    handlers.onDone?.({});
  }

  return ctrl;
}
