# -*- coding: utf-8 -*-
"""
Multi-protocol LLM provider abstraction.

All providers implement `stream_chat(...)` yielding a uniform event dict:

    {'type': 'text',     'delta': 'hello'}
    {'type': 'thinking', 'delta': 'reasoning...'}
    {'type': 'status',   'meta':  {'stage': 'start'}}
    {'type': 'error',    'message': '...'}
    {'type': 'done',     'meta':  {'finish_reason': 'stop', 'usage': {...}}}

Upstream callers (routes/chat.py) never have to know which LLM vendor is
in use — they just pipe events into SSE frames.

When adding a new provider:
  1. subclass `BaseProvider`
  2. register its class in `lib/providers/registry.py` under a short `type` key
  3. add the key to `config.example.yaml :: provider_defaults`
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict, Iterable, Iterator, List, Optional


class BaseProvider(ABC):
    """Base class for all LLM providers."""

    #: short lowercase identifier, e.g. "openai", "anthropic", "agui"
    type_key: str = "base"

    def __init__(self, *, base_url: str = "", api_key: str = "",
                 default_model: str = "", extra: Optional[Dict[str, Any]] = None):
        self.base_url = (base_url or "").rstrip("/")
        self.api_key = api_key or ""
        self.default_model = default_model or ""
        self.extra: Dict[str, Any] = extra or {}

    # ---- public API ------------------------------------------------------

    @abstractmethod
    def stream_chat(self, *,
                    messages: List[Dict[str, str]],
                    model: Optional[str] = None,
                    temperature: float = 0.7,
                    system: Optional[str] = None,
                    max_tokens: Optional[int] = None,
                    extra: Optional[Dict[str, Any]] = None) -> Iterator[Dict[str, Any]]:
        """Yield normalized events. See module docstring for the shape.

        `messages` is a list of {role, content} with roles in
        ('user','assistant','system'). A top-level `system` parameter is
        hoisted by the caller for convenience; implementations should merge it
        into the correct slot of their native format.
        """
        ...

    def list_models(self) -> List[Dict[str, Any]]:
        """Return a list of {id, name} dicts. Default: empty (caller falls back
        to the connection's `default_model`)."""
        return []

    def test_connection(self) -> Dict[str, Any]:
        """Quick smoke-test. Default: list_models; each provider may override."""
        try:
            models = self.list_models()
            return {"ok": True, "models": models, "message": "connection looks good"}
        except Exception as e:
            return {"ok": False, "models": [], "message": f"{type(e).__name__}: {e}"}

    # ---- small helpers ---------------------------------------------------

    def _resolve_model(self, model: Optional[str]) -> str:
        return (model or "").strip() or self.default_model or ""

    @staticmethod
    def _prepare_messages(messages: List[Dict[str, str]],
                          system: Optional[str]) -> List[Dict[str, str]]:
        """Ensure `system` is at the front (if provided) and roles are lowercase."""
        out: List[Dict[str, str]] = []
        if system:
            out.append({"role": "system", "content": system})
        for m in messages or []:
            role = (m.get("role") or "user").lower()
            if role not in ("user", "assistant", "system", "tool"):
                role = "user"
            content = m.get("content") or ""
            out.append({"role": role, "content": content})
        return out
