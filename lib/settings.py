# -*- coding: utf-8 -*-
"""
Local settings & encrypted secret storage.

Two responsibilities:

1. **Config loading**: parse config.example.yaml (or user-provided config.yaml)
   and expose runtime values via `get_config()`.

2. **Provider connection store**: persist an ordered list of user-defined
   connections (name + type + base_url + model + api_key) to
   `settings/providers.json`, with API keys encrypted at rest using
   AES-256-GCM. The encryption key is derived from a stable machine fingerprint
   so the file is useless on a different machine.

   We trade perfect key security for zero-user-input UX — if you want stronger
   guarantees, set PAPERIDEA_SECRET in the environment; when present it is used
   as additional key material.

The store is designed for easy CRUD:  create / list / get / update / delete /
reorder — all via simple functions, all atomic via a file lock.
"""
import base64
import hashlib
import json
import os
import platform
import time
import uuid
from threading import RLock
from typing import Any, Dict, List, Optional

try:
    import yaml  # type: ignore
except Exception:  # pragma: no cover
    yaml = None

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
_APP_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_CONFIG_EXAMPLE = os.path.join(_APP_ROOT, "config.example.yaml")
_CONFIG_OVERRIDE = os.path.join(_APP_ROOT, "config.yaml")
_SETTINGS_DIR = os.path.join(_APP_ROOT, "settings")

_PROVIDERS_FILE = os.path.join(_SETTINGS_DIR, "providers.json")
_PREFS_FILE = os.path.join(_SETTINGS_DIR, "preferences.json")
_PRESETS_FILE = os.path.join(_SETTINGS_DIR, "presets.json")

_lock = RLock()


def ensure_dirs() -> None:
    os.makedirs(_SETTINGS_DIR, exist_ok=True)


# ---------------------------------------------------------------------------
# Config (YAML)
# ---------------------------------------------------------------------------
_DEFAULT_CONFIG: Dict[str, Any] = {
    "server": {"host": "127.0.0.1", "port": 3200, "debug": False},
    "storage": {"root": "knowledge-base"},
    "settings": {"root": "settings"},
    "provider_defaults": {
        "openai": {"base_url": "https://api.openai.com/v1", "default_model": "gpt-4o-mini"},
        "deepseek": {"base_url": "https://api.deepseek.com/v1", "default_model": "deepseek-chat"},
        "anthropic": {
            "base_url": "https://api.anthropic.com/v1",
            "default_model": "claude-3-5-sonnet-latest",
            "api_version": "2023-06-01",
        },
        "google": {
            "base_url": "https://generativelanguage.googleapis.com/v1beta",
            "default_model": "gemini-2.0-flash",
        },
        "agui": {"base_url": "http://knot.woa.com", "default_model": "deepseek-v3.1"},
        "custom_openai": {
            "base_url": "http://127.0.0.1:11434/v1",
            "default_model": "llama3.1",
        },
    },
    "ui": {"default_theme": "auto"},
}

_cached_config: Optional[Dict[str, Any]] = None


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def get_config() -> Dict[str, Any]:
    """Load (and cache) merged config. Call once at startup."""
    global _cached_config
    if _cached_config is not None:
        return _cached_config

    cfg = dict(_DEFAULT_CONFIG)
    for path in (_CONFIG_EXAMPLE, _CONFIG_OVERRIDE):
        if os.path.isfile(path) and yaml is not None:
            try:
                with open(path, "r", encoding="utf-8") as f:
                    loaded = yaml.safe_load(f) or {}
                cfg = _deep_merge(cfg, loaded)
            except Exception as e:  # pragma: no cover
                print(f"[settings] failed to load {path}: {e}")

    _cached_config = cfg
    return cfg


# ---------------------------------------------------------------------------
# Encryption (AES-256-GCM with machine-derived key)
# ---------------------------------------------------------------------------
_ENC_PREFIX = "enc::v1::"  # marker so we can detect already-encrypted strings


def _machine_fingerprint() -> bytes:
    """Build a stable-but-machine-specific seed."""
    parts = [
        platform.node(),
        platform.system(),
        platform.machine(),
        str(uuid.getnode()),  # MAC address (best-effort)
        os.environ.get("PAPERIDEA_SECRET", ""),  # optional user-provided salt
    ]
    return hashlib.sha256("::".join(parts).encode("utf-8")).digest()


def _get_cipher() -> AESGCM:
    key = _machine_fingerprint()  # 32 bytes
    return AESGCM(key)


def encrypt_secret(plaintext: str) -> str:
    """Encrypt a plaintext string. Returns a string safe to store in JSON."""
    if not plaintext:
        return ""
    if plaintext.startswith(_ENC_PREFIX):
        return plaintext  # already encrypted, pass through
    nonce = os.urandom(12)
    ct = _get_cipher().encrypt(nonce, plaintext.encode("utf-8"), None)
    blob = base64.urlsafe_b64encode(nonce + ct).decode("ascii")
    return _ENC_PREFIX + blob


def decrypt_secret(ciphertext: str) -> str:
    """Inverse of `encrypt_secret`. Returns '' if input is empty or unreadable."""
    if not ciphertext:
        return ""
    if not ciphertext.startswith(_ENC_PREFIX):
        # Legacy plaintext fallback (e.g. freshly migrated configs)
        return ciphertext
    raw = base64.urlsafe_b64decode(ciphertext[len(_ENC_PREFIX):].encode("ascii"))
    nonce, ct = raw[:12], raw[12:]
    try:
        return _get_cipher().decrypt(nonce, ct, None).decode("utf-8")
    except Exception:
        # Wrong machine / tampered data / missing env salt — fail soft.
        return ""


# ---------------------------------------------------------------------------
# Providers store (CRUD)
# ---------------------------------------------------------------------------
# Shape (on disk, with api_key encrypted):
# {
#   "connections": [
#     {
#       "id":         "conn_<uuid12>",
#       "name":       "我的 OpenAI",
#       "type":       "openai" | "deepseek" | "anthropic" | "google" | "agui" | "custom_openai",
#       "base_url":   "...",
#       "api_key":    "enc::v1::...",
#       "default_model": "gpt-4o-mini",
#       "extra":      { ... provider-specific: api_version, knot_user, agent_id ... },
#       "created_at": 1700000000,
#       "updated_at": 1700000000
#     }
#   ],
#   "active_id": "conn_xxx"
# }

_PUBLIC_FIELDS = ("id", "name", "type", "base_url", "default_model",
                  "extra", "created_at", "updated_at")


def _empty_store() -> Dict[str, Any]:
    return {"connections": [], "active_id": None}


def _load_store() -> Dict[str, Any]:
    ensure_dirs()
    if not os.path.isfile(_PROVIDERS_FILE):
        return _empty_store()
    try:
        with open(_PROVIDERS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict) or "connections" not in data:
            return _empty_store()
        return data
    except Exception:
        return _empty_store()


def _save_store(store: Dict[str, Any]) -> None:
    ensure_dirs()
    tmp = _PROVIDERS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(store, f, ensure_ascii=False, indent=2)
    os.replace(tmp, _PROVIDERS_FILE)


def _public_view(conn: Dict[str, Any]) -> Dict[str, Any]:
    """Strip api_key for safe transmission to frontend."""
    view = {k: conn.get(k) for k in _PUBLIC_FIELDS}
    view["has_api_key"] = bool(conn.get("api_key"))
    return view


def list_connections() -> Dict[str, Any]:
    with _lock:
        store = _load_store()
        return {
            "connections": [_public_view(c) for c in store.get("connections", [])],
            "active_id": store.get("active_id"),
        }


def get_connection(conn_id: str, *, decrypt: bool = False) -> Optional[Dict[str, Any]]:
    with _lock:
        store = _load_store()
        for c in store.get("connections", []):
            if c.get("id") == conn_id:
                if decrypt:
                    out = dict(c)
                    out["api_key"] = decrypt_secret(c.get("api_key", ""))
                    return out
                return _public_view(c)
    return None


def upsert_connection(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Create (if no id) or update a connection. Returns the public view.

    Required fields: name, type. Optional: base_url, default_model, extra,
                     api_key (plaintext — will be encrypted before persist).
    """
    with _lock:
        store = _load_store()
        now = int(time.time())

        cid = payload.get("id")
        conns: List[Dict[str, Any]] = store.get("connections", [])
        existing: Optional[Dict[str, Any]] = None
        for c in conns:
            if c.get("id") == cid:
                existing = c
                break

        if existing is None:
            cid = cid or f"conn_{uuid.uuid4().hex[:12]}"
            conn = {
                "id": cid,
                "name": (payload.get("name") or "").strip() or "Untitled",
                "type": (payload.get("type") or "openai").strip(),
                "base_url": (payload.get("base_url") or "").strip(),
                "default_model": (payload.get("default_model") or "").strip(),
                "extra": payload.get("extra") or {},
                "api_key": encrypt_secret((payload.get("api_key") or "").strip()),
                "created_at": now,
                "updated_at": now,
            }
            conns.append(conn)
        else:
            existing["name"] = (payload.get("name") or existing["name"]).strip()
            existing["type"] = (payload.get("type") or existing["type"]).strip()
            existing["base_url"] = (payload.get("base_url") or existing.get("base_url", "")).strip()
            existing["default_model"] = (payload.get("default_model")
                                         or existing.get("default_model", "")).strip()
            if "extra" in payload:
                existing["extra"] = payload.get("extra") or {}
            new_key = (payload.get("api_key") or "").strip()
            # Frontend sends empty string when user did NOT edit the key —
            # keep the previous ciphertext in that case.
            if new_key:
                existing["api_key"] = encrypt_secret(new_key)
            existing["updated_at"] = now
            conn = existing

        # First connection auto-activates
        if not store.get("active_id"):
            store["active_id"] = conn["id"]

        store["connections"] = conns
        _save_store(store)
        return _public_view(conn)


def delete_connection(conn_id: str) -> bool:
    with _lock:
        store = _load_store()
        before = len(store.get("connections", []))
        store["connections"] = [c for c in store.get("connections", []) if c.get("id") != conn_id]
        if store.get("active_id") == conn_id:
            store["active_id"] = store["connections"][0]["id"] if store["connections"] else None
        _save_store(store)
        return len(store.get("connections", [])) != before


def set_active_connection(conn_id: str) -> bool:
    with _lock:
        store = _load_store()
        if not any(c.get("id") == conn_id for c in store.get("connections", [])):
            return False
        store["active_id"] = conn_id
        _save_store(store)
        return True


def get_active_connection(*, decrypt: bool = True) -> Optional[Dict[str, Any]]:
    with _lock:
        store = _load_store()
        aid = store.get("active_id")
        if not aid:
            return None
        return get_connection(aid, decrypt=decrypt)


# ---------------------------------------------------------------------------
# UI preferences (theme, layout, language) — small JSON, not encrypted
# ---------------------------------------------------------------------------
_DEFAULT_PREFS = {
    "theme": "auto",         # auto | light | dark
    "language": "zh-CN",
    "chat_density": "comfortable",  # comfortable | compact
    "sidebar_collapsed": False,
}


def get_preferences() -> Dict[str, Any]:
    ensure_dirs()
    if not os.path.isfile(_PREFS_FILE):
        return dict(_DEFAULT_PREFS)
    try:
        with open(_PREFS_FILE, "r", encoding="utf-8") as f:
            user = json.load(f) or {}
        merged = dict(_DEFAULT_PREFS)
        merged.update(user)
        return merged
    except Exception:
        return dict(_DEFAULT_PREFS)


def save_preferences(prefs: Dict[str, Any]) -> Dict[str, Any]:
    ensure_dirs()
    current = get_preferences()
    current.update(prefs or {})
    tmp = _PREFS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(current, f, ensure_ascii=False, indent=2)
    os.replace(tmp, _PREFS_FILE)
    return current


# ---------------------------------------------------------------------------
# System prompt presets (role cards) — Phase 1 basic, extended in Phase 3
# ---------------------------------------------------------------------------
_BUILTIN_PRESETS = [
    {
        "id": "preset_default",
        "name": "🧠 通用科研助手",
        "builtin": True,
        "system": ("你是一位严谨的科研助理。你的用户是一名研究者，正在阅读论文、构思想法、"
                   "进行实验。请用结构化的中文作答：关键结论前置，分点展开，数学公式用 LaTeX。"
                   "不确定时明确说不确定，绝不编造引用。"),
    },
    {
        "id": "preset_paper_digest",
        "name": "📄 Paper 摘要提炼",
        "builtin": True,
        "system": ("你是 Paper 摘要助手。给定一段论文内容，请依次输出：\n"
                   "1. **问题 (Problem)**：论文要解决什么？\n"
                   "2. **核心贡献 (Contributions)**：3 条要点。\n"
                   "3. **方法 (Method)**：最关键的技术点。\n"
                   "4. **实验结论 (Results)**：主要数值与 baseline 对比。\n"
                   "5. **局限与启发 (Limits & Insights)**：对我自己的研究有什么启示？"),
    },
    {
        "id": "preset_idea_critic",
        "name": "🧪 Idea 挑战者",
        "builtin": True,
        "system": ("你是我的 idea 严厉批评者。我会描述一个科研想法，你需要：\n"
                   "1. 找出 3 个最可能的致命缺陷\n"
                   "2. 列出已有文献里最接近的 2-3 份工作（若不确定则明说）\n"
                   "3. 给出 2 个可以小成本验证的实验方案\n"
                   "禁止无脑夸奖，禁止“很有前景”这种空话。"),
    },
]


def get_presets() -> List[Dict[str, Any]]:
    ensure_dirs()
    user: List[Dict[str, Any]] = []
    if os.path.isfile(_PRESETS_FILE):
        try:
            with open(_PRESETS_FILE, "r", encoding="utf-8") as f:
                user = json.load(f) or []
        except Exception:
            user = []
    # Always put builtins first, then user presets; dedupe by id.
    seen = set()
    out: List[Dict[str, Any]] = []
    for p in list(_BUILTIN_PRESETS) + list(user):
        if p.get("id") in seen:
            continue
        seen.add(p.get("id"))
        out.append(p)
    return out


def save_preset(preset: Dict[str, Any]) -> Dict[str, Any]:
    ensure_dirs()
    if not preset.get("id"):
        preset["id"] = f"preset_{uuid.uuid4().hex[:10]}"
    preset["builtin"] = False
    existing: List[Dict[str, Any]] = []
    if os.path.isfile(_PRESETS_FILE):
        try:
            with open(_PRESETS_FILE, "r", encoding="utf-8") as f:
                existing = json.load(f) or []
        except Exception:
            existing = []
    existing = [p for p in existing if p.get("id") != preset["id"]]
    existing.append(preset)
    tmp = _PRESETS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(existing, f, ensure_ascii=False, indent=2)
    os.replace(tmp, _PRESETS_FILE)
    return preset


def delete_preset(preset_id: str) -> bool:
    ensure_dirs()
    if not os.path.isfile(_PRESETS_FILE):
        return False
    with open(_PRESETS_FILE, "r", encoding="utf-8") as f:
        existing = json.load(f) or []
    new = [p for p in existing if p.get("id") != preset_id]
    if len(new) == len(existing):
        return False
    tmp = _PRESETS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(new, f, ensure_ascii=False, indent=2)
    os.replace(tmp, _PRESETS_FILE)
    return True
