# -*- coding: utf-8 -*-
"""
DeepSeek provider.

DeepSeek uses the OpenAI-compatible wire format, but:
- exposes a `reasoning_content` field on `deepseek-reasoner` / `deepseek-v3.1`
  which our OpenAIProvider already surfaces as a `thinking` event;
- default endpoint is https://api.deepseek.com/v1 .

So we simply subclass OpenAIProvider and give it a distinct type_key so the
UI can show DeepSeek-specific help text / model presets.
"""
from typing import Any, Dict, List

from .openai_provider import OpenAIProvider


_DEFAULT_MODELS: List[Dict[str, Any]] = [
    {"id": "deepseek-chat", "name": "deepseek-chat"},
    {"id": "deepseek-reasoner", "name": "deepseek-reasoner (思维链可见)"},
]


class DeepSeekProvider(OpenAIProvider):
    type_key = "deepseek"

    def list_models(self) -> List[Dict[str, Any]]:
        remote = super().list_models()
        if remote:
            return remote
        return list(_DEFAULT_MODELS)
