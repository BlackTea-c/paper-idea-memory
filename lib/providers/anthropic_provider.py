# -*- coding: utf-8 -*-
"""
Anthropic Claude provider (native messages API).

Docs: https://docs.anthropic.com/en/api/messages-streaming

Key differences vs OpenAI:
  - Endpoint:   POST /v1/messages
  - Auth:       x-api-key + anthropic-version header
  - system:     top-level `system` param, NOT a message
  - streaming events:
      event: content_block_delta  data: {"delta": {"type":"text_delta","text":"..."}}
      event: content_block_delta  data: {"delta": {"type":"thinking_delta","thinking":"..."}}
      event: message_stop
      event: message_delta        data: {"delta":{"stop_reason":"end_turn"},"usage":{...}}
      event: error                data: {"error":{"message":"..."}}
"""
import json
from typing import Any, Dict, Iterator, List, Optional

import requests

from .base import BaseProvider


_DEFAULT_MODELS: List[Dict[str, Any]] = [
    {"id": "claude-3-5-sonnet-latest",  "name": "Claude 3.5 Sonnet"},
    {"id": "claude-3-5-haiku-latest",   "name": "Claude 3.5 Haiku"},
    {"id": "claude-3-opus-latest",      "name": "Claude 3 Opus"},
    {"id": "claude-sonnet-4-20250514",  "name": "Claude Sonnet 4"},
    {"id": "claude-opus-4-20250514",    "name": "Claude Opus 4"},
]


class AnthropicProvider(BaseProvider):
    type_key = "anthropic"

    def _api_version(self) -> str:
        return (self.extra.get("api_version") or "2023-06-01").strip()

    def _headers(self) -> Dict[str, str]:
        return {
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
            "x-api-key": self.api_key,
            "anthropic-version": self._api_version(),
        }

    def list_models(self) -> List[Dict[str, Any]]:
        # Anthropic exposes /v1/models only on newer versions; fall back silently.
        if not self.base_url:
            return list(_DEFAULT_MODELS)
        try:
            resp = requests.get(f"{self.base_url}/models",
                                headers=self._headers(), timeout=15)
            resp.raise_for_status()
            data = resp.json().get("data", [])
            models = [{"id": m.get("id"),
                       "name": m.get("display_name") or m.get("id")}
                      for m in data if m.get("id")]
            return models or list(_DEFAULT_MODELS)
        except Exception:
            return list(_DEFAULT_MODELS)

    def stream_chat(self, *,
                    messages: List[Dict[str, str]],
                    model: Optional[str] = None,
                    temperature: float = 0.7,
                    system: Optional[str] = None,
                    max_tokens: Optional[int] = None,
                    extra: Optional[Dict[str, Any]] = None) -> Iterator[Dict[str, Any]]:

        # Anthropic requires non-system messages in `messages` array.
        conv_messages: List[Dict[str, str]] = []
        for m in messages or []:
            role = (m.get("role") or "user").lower()
            if role == "system":
                # fold additional system turns into the top-level system
                system = (system + "\n\n" if system else "") + (m.get("content") or "")
                continue
            if role not in ("user", "assistant"):
                role = "user"
            conv_messages.append({"role": role, "content": m.get("content") or ""})

        payload: Dict[str, Any] = {
            "model": self._resolve_model(model),
            "messages": conv_messages,
            "temperature": float(temperature),
            "stream": True,
            "max_tokens": int(max_tokens or 4096),
        }
        if system:
            payload["system"] = system
        if extra:
            payload.update({k: v for k, v in extra.items() if v is not None})

        url = f"{self.base_url}/messages"

        try:
            resp = requests.post(url, json=payload, headers=self._headers(),
                                 stream=True, timeout=300)
        except Exception as e:
            yield {"type": "error", "message": f"connect error: {e}"}
            return

        if resp.status_code >= 400:
            try:
                body = resp.text[:2000]
            except Exception:
                body = ""
            yield {"type": "error",
                   "message": f"HTTP {resp.status_code}: {body}"}
            return

        yield {"type": "status", "meta": {"stage": "start", "model": payload["model"]}}

        usage: Dict[str, Any] = {}
        finish_reason: Optional[str] = None
        current_event: Optional[str] = None

        for raw_line in resp.iter_lines(decode_unicode=False):
            if not raw_line:
                continue
            line = raw_line.decode("utf-8", errors="ignore")
            if line.startswith("event:"):
                current_event = line[6:].strip()
                continue
            if line.startswith("data:"):
                data_str = line[5:].strip()
                if not data_str:
                    continue
                try:
                    evt = json.loads(data_str)
                except Exception:
                    continue

                etype = evt.get("type") or current_event or ""

                if etype == "content_block_delta":
                    delta = evt.get("delta") or {}
                    dtype = delta.get("type")
                    if dtype == "text_delta":
                        text = delta.get("text") or ""
                        if text:
                            yield {"type": "text", "delta": text}
                    elif dtype == "thinking_delta":
                        txt = delta.get("thinking") or ""
                        if txt:
                            yield {"type": "thinking", "delta": txt}
                elif etype == "message_delta":
                    md = evt.get("delta") or {}
                    if md.get("stop_reason"):
                        finish_reason = md["stop_reason"]
                    if isinstance(evt.get("usage"), dict):
                        usage = evt["usage"]
                elif etype == "message_stop":
                    break
                elif etype == "error":
                    msg = ((evt.get("error") or {}).get("message")
                           or "anthropic stream error")
                    yield {"type": "error", "message": msg}
                    return

        yield {"type": "done",
               "meta": {"finish_reason": finish_reason, "usage": usage}}
