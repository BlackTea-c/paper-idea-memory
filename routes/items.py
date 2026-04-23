# -*- coding: utf-8 -*-
"""
Knowledge item CRUD endpoints (paper / idea / note / experiment / ...).

Routes:
  GET    /api/items                       -> list (?entity=&q=&tag=)
  GET    /api/items/<id>                  -> full item
  POST   /api/items                       -> upsert (body: {entity, ...fields})
  DELETE /api/items/<id>
  GET    /api/stats                       -> counts by entity
"""
from flask import Blueprint, jsonify, request

from lib import storage


bp = Blueprint("items", __name__, url_prefix="/api")


@bp.get("/stats")
def stats():
    return jsonify(storage.stats())


@bp.get("/items")
def list_items():
    entity = request.args.get("entity") or None
    q = request.args.get("q") or ""
    tag = request.args.get("tag") or ""
    tags = [tag] if tag else None
    return jsonify({"items": storage.list_items(entity=entity, q=q, tags=tags)})


@bp.get("/items/<item_id>")
def get_item(item_id: str):
    item = storage.get_item(item_id)
    if not item:
        return jsonify({"error": "not found"}), 404
    return jsonify(item)


@bp.post("/items")
def upsert_item():
    payload = request.get_json(force=True) or {}
    entity = (payload.get("entity") or "").strip()
    if not entity:
        return jsonify({"error": "entity is required"}), 400
    try:
        stored = storage.upsert_item(entity, payload, source=payload.get("source"))
    except Exception as e:
        return jsonify({"error": f"{type(e).__name__}: {e}"}), 400
    return jsonify({"ok": True, "item": stored})


@bp.delete("/items/<item_id>")
def delete_item(item_id: str):
    return jsonify({"ok": storage.delete_item(item_id)})
