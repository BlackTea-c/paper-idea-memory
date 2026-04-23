# -*- coding: utf-8 -*-
"""
Chat routes — provider-agnostic SSE streaming.

Endpoints:
  POST /api/chat                         -> stream one turn; SSE events
  GET  /api/chat/sessions                -> list sessions
  GET  /api/chat/sessions/<id>           -> full session
  POST /api/chat/sessions                -> create/update (upsert) a session
  DELETE /api/chat/sessions/<id>         -> delete a session

SSE events emitted by /api/chat:
  event: status      {stage, model}
  event: text        {delta}
  event: thinking    {delta}
  event: error       {message}
  event: done        {finish_reason, usage, meta}
"""
import json
import traceback
from typing import Any, Dict, List

from flask import Blueprint, Response, jsonify, request

from lib import settings as S
from lib import storage
from lib.providers import build_provider
from lib.sse import SSE_HEADERS, sse


bp = Blueprint("chat", __name__, url_prefix="/api/chat")


# --- session CRUD ---------------------------------------------------------

@bp.get("/sessions")
def list_sessions():
    return jsonify({"sessions": storage.list_sessions()})


@bp.get("/sessions/<session_id>")
def get_session(session_id: str):
    s = storage.get_session(session_id)
    if not s:
        return jsonify({"error": "not found"}), 404
    return jsonify(s)


@bp.post("/sessions")
def upsert_session():
    payload = request.get_json(force=True) or {}
    saved = storage.save_session(payload)
    return jsonify({"ok": True, "session": saved})


@bp.delete("/sessions/<session_id>")
def delete_session(session_id: str):
    return jsonify({"ok": storage.delete_session(session_id)})


# --- streaming turn --------------------------------------------------------

@bp.post("")
def stream_chat():
    """
    Body:
      {
        "connection_id": "conn_xxx",     # required (or fall back to active)
        "model":         "gpt-4o-mini",  # overrides connection.default_model
        "temperature":   0.7,
        "max_tokens":    4096,
        "system":        "...",          # optional top-level system prompt
        "messages":      [{role, content}, ...],
        "extra":         {...}           # provider-specific pass-through
      }
    """
    data = request.get_json(force=True) or {}

    conn_id = (data.get("connection_id") or "").strip()
    if conn_id:
        conn = S.get_connection(conn_id, decrypt=True)
    else:
        conn = S.get_active_connection(decrypt=True)
    if not conn:
        return jsonify({"error": "no active connection — please configure one "
                                  "in Settings > Connections first"}), 400

    model = (data.get("model") or "").strip() or conn.get("default_model") or ""
    temperature = float(data.get("temperature", 0.7))
    max_tokens = data.get("max_tokens")
    system = data.get("system") or None
    messages: List[Dict[str, Any]] = data.get("messages") or []
    extra: Dict[str, Any] = data.get("extra") or {}

    if not messages:
        return jsonify({"error": "messages is required"}), 400

    try:
        provider = build_provider(conn)
    except Exception as e:
        return jsonify({"error": f"{type(e).__name__}: {e}"}), 400

    def generate():
        try:
            yield sse("init", {
                "connection": {"id": conn.get("id"),
                               "name": conn.get("name"),
                               "type": conn.get("type")},
                "model": model,
            })
            for ev in provider.stream_chat(
                messages=messages,
                model=model,
                temperature=temperature,
                system=system,
                max_tokens=max_tokens,
                extra=extra,
            ):
                et = ev.get("type")
                if et == "text":
                    yield sse("text", {"delta": ev.get("delta", "")})
                elif et == "thinking":
                    yield sse("thinking", {"delta": ev.get("delta", "")})
                elif et == "status":
                    yield sse("status", ev.get("meta") or {})
                elif et == "error":
                    yield sse("error", {"message": ev.get("message", "")})
                    return
                elif et == "done":
                    yield sse("done", ev.get("meta") or {})
                    return
        except Exception as e:
            traceback.print_exc()
            yield sse("error", {"message": f"{type(e).__name__}: {e}"})

    return Response(generate(), mimetype="text/event-stream",
                    headers=SSE_HEADERS)
