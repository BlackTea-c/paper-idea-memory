# -*- coding: utf-8 -*-
"""
Provider / connection management endpoints.

Routes:
  GET    /api/providers/types          -> list supported provider types (meta)
  GET    /api/providers/connections    -> list user connections (api_key redacted)
  POST   /api/providers/connections    -> create or update a connection
  DELETE /api/providers/connections/<id>
  POST   /api/providers/connections/<id>/activate
  POST   /api/providers/connections/<id>/test    -> ping + list models
  GET    /api/providers/connections/<id>/models  -> list models (for model picker)
"""
from flask import Blueprint, jsonify, request

from lib import settings as S
from lib.providers import build_provider, list_provider_types


bp = Blueprint("providers", __name__, url_prefix="/api/providers")


@bp.get("/types")
def types():
    return jsonify({"types": list_provider_types()})


@bp.get("/connections")
def list_conns():
    return jsonify(S.list_connections())


@bp.post("/connections")
def upsert_conn():
    payload = request.get_json(force=True) or {}
    conn = S.upsert_connection(payload)
    return jsonify({"ok": True, "connection": conn})


@bp.delete("/connections/<conn_id>")
def delete_conn(conn_id: str):
    ok = S.delete_connection(conn_id)
    return jsonify({"ok": ok})


@bp.post("/connections/<conn_id>/activate")
def activate_conn(conn_id: str):
    ok = S.set_active_connection(conn_id)
    return jsonify({"ok": ok})


@bp.post("/connections/<conn_id>/test")
def test_conn(conn_id: str):
    conn = S.get_connection(conn_id, decrypt=True)
    if not conn:
        return jsonify({"ok": False, "message": "connection not found"}), 404
    try:
        provider = build_provider(conn)
        return jsonify(provider.test_connection())
    except Exception as e:
        return jsonify({"ok": False,
                        "message": f"{type(e).__name__}: {e}"}), 200


@bp.get("/connections/<conn_id>/models")
def list_models(conn_id: str):
    conn = S.get_connection(conn_id, decrypt=True)
    if not conn:
        return jsonify({"models": [], "error": "connection not found"}), 404
    try:
        provider = build_provider(conn)
        return jsonify({"models": provider.list_models(),
                        "default_model": conn.get("default_model", "")})
    except Exception as e:
        return jsonify({"models": [], "error": f"{type(e).__name__}: {e}"}), 200
