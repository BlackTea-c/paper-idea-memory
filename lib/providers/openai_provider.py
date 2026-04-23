# -*- coding: utf-8 -*-
"""
OpenAI provider (also used for any OpenAI-compatible endpoint).

Reference endpoints:
  POST {base_url}/chat/completions  (SSE `data: {json}\\n\\n`, terminator `[DONE]`)
  GET  {base_url}/models

Works with: OpenAI, Groq, Together, Fireworks, Moonshot, 01.ai,
Ollama/LM-Studio (`http://127.0.0.1:11434/v1`), and many more.
"""
import json
from typing import Any, Dict, Iterator, List, Optional

import requests

from .base import BaseProvider


class OpenAIProvider(BaseProvider):
    type_key = "openai"

    def _headers(self) -> Dict[str, str]:
        h = {
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        }
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        return h

    def list_models(self) -> List[Dict[str, Any]]:
        if not self.base_url:
            return []
        try:
            resp = requests.get(f"{self.base_url}/models",
                                headers=self._headers(), timeout=15)
            resp.raise_for_status()
            data = resp.json()
            items = data.get("data") if isinstance(data, dict) else data
            models: List[Dict[str, Any]] = []
            for m in (items or []):
                mid = m.get("id") if isinstance(m, dict) else str(m)
                if not mid:
                    continue
                models.append({"id": mid, "name": mid})
            return models
        except Exception:
            return []

    def stream_chat(self, *,
                    messages: List[Dict[str, str]],
                    model: Optional[str] = None,
                    temperature: float = 0.7,
                    system: Optional[str] = None,
                    max_tokens: Optional[int] = None,
                    extra: Optional[Dict[str, Any]] = None) -> Iterator[Dict[str, Any]]:
        payload: Dict[str, Any] = {
            "model": self._resolve_model(model),
            "messages": self._prepare_messages(messages, system),
            "temperature": float(temperature),
            "stream": True,
        }
        if max_tokens:
            payload["max_tokens"] = int(max_tokens)
        if extra:
            payload.update({k: v for k, v in extra.items() if v is not None})

        url = f"{self.base_url}/chat/completions"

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

        finish_reason = None
        usage: Dict[str, Any] = {}

        for raw_line in resp.iter_lines(decode_unicode=False):
            if not raw_line:
                continue
            line = raw_line.decode("utf-8", errors="ignore").strip()
            if line.startswith(":"):  # SSE comment / keepalive
                continue
            if line.startswith("data:"):
                line = line[5:].strip()
            if not line:
                continue
            if line == "[DONE]":
                break
            try:
                evt = json.loads(line)
            except Exception:
                continue

            # Collect usage if the provider streams it at the end
            if isinstance(evt.get("usage"), dict):
                usage = evt["usage"]

            for choice in evt.get("choices", []) or []:
                delta = choice.get("delta") or {}
                # Reasoning-style models may expose a parallel `reasoning_content`
                reasoning = delta.get("reasoning_content") or delta.get("reasoning")
                if reasoning:
                    yield {"type": "thinking", "delta": reasoning}

                content = delta.get("content")
                if content:
                    yield {"type": "text", "delta": content}

                fr = choice.get("finish_reason")
                if fr:
                    finish_reason = fr

        yield {"type": "done",
               "meta": {"finish_reason": finish_reason, "usage": usage}}
