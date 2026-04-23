# -*- coding: utf-8 -*-
"""
Google Gemini provider (native generateContent streaming API).

Endpoint:
  POST {base_url}/models/{model}:streamGenerateContent?alt=sse&key=<API_KEY>

Streaming frames (SSE): each `data:` carries a full GenerateContentResponse
chunk; we aggregate `candidates[0].content.parts[].text`.

Reasoning (thinking) streaming is surfaced as parts with `thought: true`
on gemini-2.x thinking models; we emit them as `thinking` events.
"""
import json
from typing import Any, Dict, Iterator, List, Optional

import requests

from .base import BaseProvider


_DEFAULT_MODELS: List[Dict[str, Any]] = [
    {"id": "gemini-2.0-flash",        "name": "Gemini 2.0 Flash"},
    {"id": "gemini-2.0-flash-exp",    "name": "Gemini 2.0 Flash (exp)"},
    {"id": "gemini-2.5-pro",          "name": "Gemini 2.5 Pro"},
    {"id": "gemini-2.5-flash",        "name": "Gemini 2.5 Flash"},
    {"id": "gemini-1.5-pro",          "name": "Gemini 1.5 Pro"},
]

# Google uses "user" / "model" roles in `contents[].role`, and no system role
# inside contents — instead it takes `systemInstruction` at the top level.
_ROLE_MAP = {"user": "user", "assistant": "model", "system": "user"}


class GoogleProvider(BaseProvider):
    type_key = "google"

    def _url(self, model: str, stream: bool = True) -> str:
        verb = "streamGenerateContent" if stream else "generateContent"
        q = f"?alt=sse&key={self.api_key}" if stream else f"?key={self.api_key}"
        return f"{self.base_url}/models/{model}:{verb}{q}"

    def list_models(self) -> List[Dict[str, Any]]:
        if not self.api_key or not self.base_url:
            return list(_DEFAULT_MODELS)
        try:
            resp = requests.get(f"{self.base_url}/models?key={self.api_key}",
                                timeout=15)
            resp.raise_for_status()
            items = resp.json().get("models", []) or []
            models: List[Dict[str, Any]] = []
            for m in items:
                name = m.get("name") or ""
                # name comes as "models/gemini-2.0-flash" — trim prefix
                mid = name.split("/", 1)[-1] if name else ""
                methods = m.get("supportedGenerationMethods") or []
                if not mid or "generateContent" not in methods:
                    continue
                models.append({"id": mid, "name": m.get("displayName") or mid})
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

        chosen_model = self._resolve_model(model)

        # Build `contents`. System is hoisted to `systemInstruction`.
        contents: List[Dict[str, Any]] = []
        sys_inst: Optional[str] = system
        for m in messages or []:
            role = (m.get("role") or "user").lower()
            if role == "system":
                sys_inst = (sys_inst + "\n\n" if sys_inst else "") + (m.get("content") or "")
                continue
            g_role = _ROLE_MAP.get(role, "user")
            contents.append({
                "role": g_role,
                "parts": [{"text": m.get("content") or ""}],
            })

        body: Dict[str, Any] = {
            "contents": contents,
            "generationConfig": {
                "temperature": float(temperature),
            },
        }
        if max_tokens:
            body["generationConfig"]["maxOutputTokens"] = int(max_tokens)
        if sys_inst:
            body["systemInstruction"] = {"parts": [{"text": sys_inst}]}
        if extra:
            body["generationConfig"].update(
                {k: v for k, v in extra.items() if v is not None}
            )

        url = self._url(chosen_model, stream=True)
        try:
            resp = requests.post(url, json=body,
                                 headers={"Content-Type": "application/json",
                                          "Accept": "text/event-stream"},
                                 stream=True, timeout=300)
        except Exception as e:
            yield {"type": "error", "message": f"connect error: {e}"}
            return

        if resp.status_code >= 400:
            try:
                body_text = resp.text[:2000]
            except Exception:
                body_text = ""
            yield {"type": "error",
                   "message": f"HTTP {resp.status_code}: {body_text}"}
            return

        yield {"type": "status", "meta": {"stage": "start", "model": chosen_model}}

        finish_reason: Optional[str] = None
        usage: Dict[str, Any] = {}

        for raw_line in resp.iter_lines(decode_unicode=False):
            if not raw_line:
                continue
            line = raw_line.decode("utf-8", errors="ignore").strip()
            if line.startswith(":"):
                continue
            if line.startswith("data:"):
                line = line[5:].strip()
            if not line:
                continue
            try:
                evt = json.loads(line)
            except Exception:
                continue

            for cand in evt.get("candidates", []) or []:
                content = cand.get("content") or {}
                for part in content.get("parts", []) or []:
                    text = part.get("text")
                    if not text:
                        continue
                    if part.get("thought"):
                        yield {"type": "thinking", "delta": text}
                    else:
                        yield {"type": "text", "delta": text}
                fr = cand.get("finishReason")
                if fr:
                    finish_reason = fr

            if isinstance(evt.get("usageMetadata"), dict):
                usage = evt["usageMetadata"]

        yield {"type": "done",
               "meta": {"finish_reason": finish_reason, "usage": usage}}
