# -*- coding: utf-8 -*-
"""
Paper · Idea · Memory — Flask entry point.

Responsibilities are kept lean here: all business logic lives under routes/.

Endpoint groups (see routes/*.py for details):
  /api/providers/...    connection CRUD + model list + test
  /api/chat[/...]       SSE streaming chat + session CRUD
  /api/items[/...]      knowledge entity CRUD
  /api/prefs            UI preferences
  /api/presets          system prompt presets
"""
import os
import sys

from flask import Flask, send_from_directory
from flask_cors import CORS

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import settings as _settings  # noqa: E402
from lib import storage as _storage    # noqa: E402
from routes.chat import bp as chat_bp              # noqa: E402
from routes.items import bp as items_bp            # noqa: E402
from routes.providers import bp as providers_bp    # noqa: E402
from routes.settings import bp as prefs_bp         # noqa: E402


APP_ROOT = os.path.dirname(os.path.abspath(__file__))
PUBLIC_DIR = os.path.join(APP_ROOT, "public")


def create_app() -> Flask:
    app = Flask(__name__, static_folder=None)
    CORS(app)

    # Load config & warm up directories on startup
    _settings.get_config()
    _settings.ensure_dirs()
    _storage.ensure_dirs()

    # Register API blueprints
    app.register_blueprint(providers_bp)
    app.register_blueprint(chat_bp)
    app.register_blueprint(items_bp)
    app.register_blueprint(prefs_bp)

    # Static frontend
    @app.route("/")
    def _index():
        return send_from_directory(PUBLIC_DIR, "index.html")

    @app.route("/<path:path>")
    def _static_proxy(path):
        return send_from_directory(PUBLIC_DIR, path)

    @app.get("/api/health")
    def _health():
        return {"ok": True, "app": "paper-idea-memory"}

    return app


app = create_app()


if __name__ == "__main__":
    cfg = _settings.get_config()["server"]
    host = os.environ.get("HOST", cfg.get("host", "127.0.0.1"))
    port = int(os.environ.get("PORT", cfg.get("port", 3200)))
    debug = os.environ.get("DEBUG", "0") == "1" or bool(cfg.get("debug"))
    banner = f"\n🧠 Paper · Idea · Memory is listening on http://{host}:{port}\n"
    print(banner)
    app.run(host=host, port=port, debug=debug, threaded=True)
