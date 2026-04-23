# -*- coding: utf-8 -*-
"""
AG-UI protocol provider (knot.woa.com style).

Re-uses the event model established by iwiki-knowbase-dev, but adapts it to
this project's unified streaming protocol.

Connection params (stored in `extra` of the settings connection):
  - agent_id          : AG-UI agent id (required)
  - knot_user         : x-knot-api-user (企微英文名)  (required)
  - workspace_uuid    : optional agent_client_uuid

The `api_key` field holds x-knot-api-token.

Messages are concatenated into a single `message` turn (AG-UI is
turn-oriented; we flatten history as `[历史-角色]` blocks so that the backend
still sees the conversation context) — mirrors iwiki's approach.
"""
import json
from typing import Any, Dict, Iterator, List, Optional, Tuple

import requests

from .base import BaseProvider


_DEFAULT_MODELS: List[Dict[str, Any]] = [
    {"id": "deepseek-v3.1",                   "name": "deepseek-v3.1"},
    {"id": "deepseek-v3.2",                   "name": "deepseek-v3.2"},
    {"id": "glm-4.7",                         "name": "glm-4.7"},
    {"id": "glm-5.1",                         "name": "glm-5.1"},
    {"id": "claude-4.6-sonnet",               "name": "claude-4.6-sonnet"},
    {"id": "claude-4.6-sonnet-1m-context",    "name": "claude-4.6-sonnet-1m"},
    {"id": "claude-4.6-opus",                 "name": "claude-4.6-opus"},
    {"id": "claude-4.7-opus",                 "name": "claude-4.7-opus"},
    {"id": "gpt-5.4",                         "name": "gpt-5.4"},
    {"id": "hy3-dev0402",                     "name": "hy3-dev0402"},
]


def _flatten_messages(messages: List[Dict[str, str]],
                      system: Optional[str]) -> Tuple[str, str]:
    """Split messages into (background_knowledge, user_message).

    The most recent user message becomes the `message` parameter; earlier turns
    + any system text are concatenated into `background_knowledge` so the
    agent can see context.
    """
    if not messages:
        return (system or "", "")

    # Find the last user message; everything else goes into history.
    last_user_idx = -1
    for i in range(len(messages) - 1, -1, -1):
        if (messages[i].get("role") or "").lower() == "user":
            last_user_idx = i
            break

    if last_user_idx < 0:
        # no user turn — treat the final message as the prompt
        return (system or "", messages[-1].get("content", ""))

    user_text = messages[last_user_idx].get("content", "")

    history_parts: List[str] = []
    for i, m in enumerate(messages):
        if i == last_user_idx:
            continue
        role = (m.get("role") or "user").lower()
        c = (m.get("content") or "").strip()
        if not c:
            continue
        label = {"assistant": "历史-助手", "system": "系统", "user": "历史-用户"}.get(role, role)
        history_parts.append(f"[{label}]\n{c}")

    if system:
        history_parts.insert(0, system)

    return ("\n\n".join(history_parts), user_text)


class AGUIProvider(BaseProvider):
    type_key = "agui"

    def _endpoint(self, agent_id: str) -> str:
        return f"{self.base_url}/apigw/api/v1/agents/agui/{agent_id}"

    def _headers(self) -> Dict[str, str]:
        return {
            "x-knot-api-token": self.api_key,
            "x-knot-api-user": (self.extra.get("knot_user") or "").strip(),
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        }

    def list_models(self) -> List[Dict[str, Any]]:
        # AG-UI doesn't expose /models; serve a curated default list.
        return list(_DEFAULT_MODELS)

    def stream_chat(self, *,
                    messages: List[Dict[str, str]],
                    model: Optional[str] = None,
                    temperature: float = 0.3,
                    system: Optional[str] = None,
                    max_tokens: Optional[int] = None,
                    extra: Optional[Dict[str, Any]] = None) -> Iterator[Dict[str, Any]]:

        agent_id = (self.extra.get("agent_id") or "").strip()
        if not agent_id:
            yield {"type": "error",
                   "message": "AG-UI 连接缺少 agent_id（请在连接设置里填写）"}
            return
        if not self.extra.get("knot_user"):
            yield {"type": "error",
                   "message": "AG-UI 连接缺少 knot_user（企微英文名）"}
            return

        background, user_text = _flatten_messages(messages, system)
        conversation_id = (extra or {}).get("conversation_id", "") or ""
        workspace_uuid = (self.extra.get("workspace_uuid") or "").strip()

        body = {
            "input": {
                "message": user_text,
                "conversation_id": conversation_id,
                "model": self._resolve_model(model),
                "stream": True,
                "enable_web_search": bool((extra or {}).get("enable_web_search", False)),
                "chat_extra": {
                    "agent_client_uuid": workspace_uuid,
                    "attached_images": [],
                    "extra_headers": {},
                    "background_knowledge": background,
                },
                "temperature": float(temperature),
            }
        }

        try:
            resp = requests.post(self._endpoint(agent_id), json=body,
                                 headers=self._headers(), stream=True, timeout=300)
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

        yield {"type": "status",
               "meta": {"stage": "start", "model": body["input"]["model"]}}

        conv_id_out = ""
        finish_reason: Optional[str] = None

        for raw_line in resp.iter_lines(decode_unicode=False):
            if not raw_line:
                continue
            line = raw_line.decode("utf-8", errors="ignore")
            if line.startswith("data:"):
                line = line[5:].strip()
            else:
                line = line.strip()
            if not line or line == "[DONE]":
                if line == "[DONE]":
                    break
                continue
            try:
                msg = json.loads(line)
            except Exception:
                continue
            t = (msg.get("type") or "").replace("_", "").lower()
            raw = msg.get("rawEvent") or {}

            cid = raw.get("conversation_id")
            if cid:
                conv_id_out = cid

            if t == "textmessagecontent":
                chunk = raw.get("content") or raw.get("delta") or ""
                if chunk:
                    yield {"type": "text", "delta": chunk}
            elif t == "thinkingtextmessagecontent" or t == "reasoningmessagecontent":
                chunk = raw.get("content") or raw.get("delta") or ""
                if chunk:
                    yield {"type": "thinking", "delta": chunk}
            elif t == "stepstarted":
                yield {"type": "status",
                       "meta": {"stage": raw.get("step_name", "step")}}
            elif t == "runfinished":
                finish_reason = "stop"
            elif t == "runerror":
                tip = raw.get("tip_option") or {}
                message = tip.get("content") or raw.get("message") or "agent run error"
                yield {"type": "error", "message": message}
                return

        yield {"type": "done",
               "meta": {"finish_reason": finish_reason,
                        "conversation_id": conv_id_out}}
