# -*- coding: utf-8 -*-
"""
UI preference + system prompt preset endpoints.

Routes:
  GET  /api/prefs                  -> current UI prefs
  POST /api/prefs                  -> save partial prefs (theme, language, ...)
  GET  /api/presets                -> list built-in + user presets
  POST /api/presets                -> create / update a user preset
  DELETE /api/presets/<id>
"""
from flask import Blueprint, jsonify, request

from lib import settings as S


bp = Blueprint("prefs", __name__, url_prefix="/api")


@bp.get("/prefs")
def get_prefs():
    return jsonify(S.get_preferences())


@bp.post("/prefs")
def save_prefs():
    payload = request.get_json(force=True) or {}
    return jsonify(S.save_preferences(payload))


@bp.get("/presets")
def list_presets():
    return jsonify({"presets": S.get_presets()})


@bp.post("/presets")
def save_preset():
    payload = request.get_json(force=True) or {}
    return jsonify({"ok": True, "preset": S.save_preset(payload)})


@bp.delete("/presets/<preset_id>")
def delete_preset(preset_id: str):
    return jsonify({"ok": S.delete_preset(preset_id)})
