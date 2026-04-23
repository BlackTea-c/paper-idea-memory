# -*- coding: utf-8 -*-
"""
File-based knowledge store for paper-idea-memory.

Layout:
  knowledge-base/
    index.json              — global index (id -> summary card)
    papers/<slug>.json
    ideas/<slug>.json
    notes/<slug>.json
    experiments/<slug>.json
    reading-logs/<slug>.json
    concepts/<slug>.json
    chats/<session_id>.json — chat sessions (separate namespace)
    raw/                    — uploaded PDFs / pasted Markdown snapshots
    assets/                 — images, attachments

CRUD-friendly design:
  - Every item carries  id / entity / title / created_at / updated_at / version
  - upsert_item merges tags / summary / body cleanly
  - Search is in-memory over the index for Phase 1; migrate to SQLite later.
"""
import hashlib
import json
import os
import re
import time
import uuid
from threading import RLock
from typing import Any, Dict, Iterable, List, Optional

from .settings import get_config

_lock = RLock()


# ---------------------------------------------------------------------------
# Entity catalogue — extend here to add new knowledge kinds.
# ---------------------------------------------------------------------------
ENTITIES: Dict[str, Dict[str, str]] = {
    "papers":       {"name": "论文", "icon": "📄"},
    "ideas":        {"name": "灵感", "icon": "💡"},
    "notes":        {"name": "笔记", "icon": "📝"},
    "experiments":  {"name": "实验", "icon": "🧪"},
    "reading-logs": {"name": "阅读记录", "icon": "📚"},
    "concepts":     {"name": "概念", "icon": "📖"},
}


def _root() -> str:
    cfg = get_config()
    app_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(app_root, cfg["storage"]["root"])


def ensure_dirs() -> None:
    root = _root()
    os.makedirs(root, exist_ok=True)
    for entity in ENTITIES:
        os.makedirs(os.path.join(root, entity), exist_ok=True)
    for extra in ("chats", "raw", "assets"):
        os.makedirs(os.path.join(root, extra), exist_ok=True)
    idx = os.path.join(root, "index.json")
    if not os.path.isfile(idx):
        with open(idx, "w", encoding="utf-8") as f:
            json.dump({"items": [], "updated_at": int(time.time())},
                      f, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# Low-level helpers
# ---------------------------------------------------------------------------
_SLUG_RE = re.compile(r"[^0-9a-z\u4e00-\u9fa5\-_]+")


def _slugify(text: str) -> str:
    s = (text or "").strip().lower()
    s = re.sub(r"[\s/\\]+", "-", s)
    s = _SLUG_RE.sub("", s)
    s = s.strip("-") or uuid.uuid4().hex[:8]
    return s[:60]


def _hash_key(entity: str, title: str) -> str:
    return hashlib.md5(f"{entity}::{title}".encode("utf-8")).hexdigest()[:12]


def _index_path() -> str:
    return os.path.join(_root(), "index.json")


def _load_index() -> Dict[str, Any]:
    ensure_dirs()
    with open(_index_path(), "r", encoding="utf-8") as f:
        return json.load(f)


def _save_index(idx: Dict[str, Any]) -> None:
    idx["updated_at"] = int(time.time())
    tmp = _index_path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(idx, f, ensure_ascii=False, indent=2)
    os.replace(tmp, _index_path())


def _entity_dir(entity: str) -> str:
    if entity not in ENTITIES:
        raise ValueError(f"unknown entity: {entity}")
    return os.path.join(_root(), entity)


# ---------------------------------------------------------------------------
# Raw snapshots (uploaded PDFs / pasted markdown)
# ---------------------------------------------------------------------------
def save_raw_doc(docid: str, title: str, url: str, content: str) -> Dict[str, Any]:
    ensure_dirs()
    docid = docid or uuid.uuid4().hex[:10]
    p = os.path.join(_root(), "raw", f"{docid}.md")
    meta = {
        "docid": str(docid),
        "title": title,
        "url": url,
        "saved_at": int(time.time()),
        "bytes": len(content.encode("utf-8")),
    }
    with open(p, "w", encoding="utf-8") as f:
        f.write(content)
    with open(p + ".meta.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    return meta


# ---------------------------------------------------------------------------
# Item CRUD
# ---------------------------------------------------------------------------
def upsert_item(entity: str, item: Dict[str, Any],
                source: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Insert or merge a knowledge item.

    Every item is normalized to carry:
      id, entity, title, summary, body, tags, extra, sources,
      created_at, updated_at, version
    """
    with _lock:
        ensure_dirs()
        if entity not in ENTITIES:
            raise ValueError(f"unknown entity: {entity}")

        title = (item.get("title") or "").strip()
        if not title:
            raise ValueError("item.title is required")

        key = _hash_key(entity, title)
        slug = _slugify(title) + "-" + key
        path = os.path.join(_entity_dir(entity), f"{slug}.json")

        existing = None
        if os.path.isfile(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    existing = json.load(f)
            except Exception:
                existing = None

        now = int(time.time())
        if existing:
            merged = dict(existing)
            merged["title"] = title
            merged["summary"] = item.get("summary") or existing.get("summary", "")
            merged["body"] = item.get("body", existing.get("body", ""))
            merged["tags"] = sorted(set((existing.get("tags") or []) + (item.get("tags") or [])))
            merged["extra"] = {**(existing.get("extra") or {}), **(item.get("extra") or {})}
            sources = list(existing.get("sources") or [])
            if source and not any(s.get("docid") == source.get("docid") for s in sources):
                sources.append(source)
            merged["sources"] = sources
            merged["updated_at"] = now
            merged["version"] = int(existing.get("version", 1)) + 1
            stored = merged
        else:
            stored = {
                "id": slug,
                "entity": entity,
                "title": title,
                "summary": item.get("summary", ""),
                "body": item.get("body", ""),
                "tags": sorted(set(item.get("tags") or [])),
                "extra": item.get("extra") or {},
                "sources": [source] if source else [],
                "created_at": now,
                "updated_at": now,
                "version": 1,
            }

        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(stored, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)

        # Update index
        idx = _load_index()
        idx["items"] = [x for x in idx.get("items", []) if x.get("id") != stored["id"]]
        idx["items"].append({
            "id": stored["id"],
            "entity": stored["entity"],
            "title": stored["title"],
            "summary": stored["summary"],
            "tags": stored["tags"],
            "updated_at": stored["updated_at"],
            "version": stored["version"],
        })
        _save_index(idx)
        return stored


def list_items(entity: Optional[str] = None, q: str = "",
               tags: Optional[Iterable[str]] = None) -> List[Dict[str, Any]]:
    idx = _load_index()
    items = list(idx.get("items", []))
    if entity:
        items = [x for x in items if x.get("entity") == entity]
    if q:
        qlow = q.lower()
        items = [x for x in items if qlow in (x.get("title") or "").lower()
                 or qlow in (x.get("summary") or "").lower()
                 or any(qlow in (t or "").lower() for t in x.get("tags", []))]
    if tags:
        want = {t.lower() for t in tags}
        items = [x for x in items if want & {(t or "").lower() for t in x.get("tags", [])}]
    items.sort(key=lambda x: x.get("updated_at", 0), reverse=True)
    return items


def get_item(item_id: str) -> Optional[Dict[str, Any]]:
    ensure_dirs()
    for entity in ENTITIES:
        p = os.path.join(_entity_dir(entity), f"{item_id}.json")
        if os.path.isfile(p):
            with open(p, "r", encoding="utf-8") as f:
                return json.load(f)
    return None


def delete_item(item_id: str) -> bool:
    with _lock:
        ensure_dirs()
        for entity in ENTITIES:
            p = os.path.join(_entity_dir(entity), f"{item_id}.json")
            if os.path.isfile(p):
                os.remove(p)
                idx = _load_index()
                idx["items"] = [x for x in idx.get("items", []) if x.get("id") != item_id]
                _save_index(idx)
                return True
        return False


def stats() -> Dict[str, Any]:
    idx = _load_index()
    counts = {k: 0 for k in ENTITIES}
    for x in idx.get("items", []):
        e = x.get("entity")
        if e in counts:
            counts[e] += 1
    return {
        "total": len(idx.get("items", [])),
        "by_entity": counts,
        "entities": ENTITIES,
        "updated_at": idx.get("updated_at"),
    }


# ---------------------------------------------------------------------------
# Chat sessions (Phase 1: basic CRUD, multi-session-friendly)
# ---------------------------------------------------------------------------
def _chats_dir() -> str:
    return os.path.join(_root(), "chats")


def list_sessions() -> List[Dict[str, Any]]:
    ensure_dirs()
    out: List[Dict[str, Any]] = []
    for fn in os.listdir(_chats_dir()):
        if not fn.endswith(".json"):
            continue
        try:
            with open(os.path.join(_chats_dir(), fn), "r", encoding="utf-8") as f:
                s = json.load(f)
            out.append({
                "id": s.get("id"),
                "title": s.get("title") or "未命名会话",
                "preset_id": s.get("preset_id"),
                "connection_id": s.get("connection_id"),
                "model": s.get("model"),
                "message_count": len(s.get("messages", [])),
                "created_at": s.get("created_at"),
                "updated_at": s.get("updated_at"),
            })
        except Exception:
            continue
    out.sort(key=lambda x: x.get("updated_at", 0), reverse=True)
    return out


def get_session(session_id: str) -> Optional[Dict[str, Any]]:
    p = os.path.join(_chats_dir(), f"{session_id}.json")
    if not os.path.isfile(p):
        return None
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def save_session(session: Dict[str, Any]) -> Dict[str, Any]:
    with _lock:
        ensure_dirs()
        now = int(time.time())
        if not session.get("id"):
            session["id"] = f"chat_{uuid.uuid4().hex[:12]}"
            session["created_at"] = now
        session["updated_at"] = now
        session.setdefault("title", "新会话")
        session.setdefault("messages", [])
        p = os.path.join(_chats_dir(), f"{session['id']}.json")
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(session, f, ensure_ascii=False, indent=2)
        os.replace(tmp, p)
        return session


def delete_session(session_id: str) -> bool:
    with _lock:
        p = os.path.join(_chats_dir(), f"{session_id}.json")
        if not os.path.isfile(p):
            return False
        os.remove(p)
        return True
