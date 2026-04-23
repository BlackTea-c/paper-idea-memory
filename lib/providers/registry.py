# -*- coding: utf-8 -*-
"""Provider registry + factory.

To add a new provider:
  1. subclass BaseProvider in a new module under lib/providers/
  2. register it here in PROVIDER_CLASSES
  3. (optional) add a default entry to config.example.yaml :: provider_defaults
"""
from typing import Any, Dict, List, Optional, Type

from .base import BaseProvider
from .openai_provider import OpenAIProvider
from .deepseek_provider import DeepSeekProvider
from .anthropic_provider import AnthropicProvider
from .google_provider import GoogleProvider
from .agui_provider import AGUIProvider
from .custom_openai_provider import CustomOpenAIProvider


PROVIDER_CLASSES: Dict[str, Type[BaseProvider]] = {
    OpenAIProvider.type_key:         OpenAIProvider,
    DeepSeekProvider.type_key:       DeepSeekProvider,
    AnthropicProvider.type_key:      AnthropicProvider,
    GoogleProvider.type_key:         GoogleProvider,
    AGUIProvider.type_key:           AGUIProvider,
    CustomOpenAIProvider.type_key:   CustomOpenAIProvider,
}


PROVIDER_META: List[Dict[str, Any]] = [
    {
        "type": "openai",
        "label": "OpenAI",
        "icon": "🟢",
        "description": "OpenAI 官方及任意 OpenAI 兼容 endpoint（Groq / Together / Fireworks...）。",
        "fields": ["base_url", "api_key", "default_model"],
    },
    {
        "type": "deepseek",
        "label": "DeepSeek",
        "icon": "🐋",
        "description": "DeepSeek 官方。deepseek-reasoner 支持思维链流式。",
        "fields": ["base_url", "api_key", "default_model"],
    },
    {
        "type": "anthropic",
        "label": "Anthropic Claude",
        "icon": "🟠",
        "description": "Claude messages API，支持 thinking 流。",
        "fields": ["base_url", "api_key", "default_model", "api_version"],
    },
    {
        "type": "google",
        "label": "Google Gemini",
        "icon": "🔷",
        "description": "Google AI Studio Gemini，支持 thought streaming。",
        "fields": ["base_url", "api_key", "default_model"],
    },
    {
        "type": "agui",
        "label": "AG-UI (knot.woa)",
        "icon": "🧠",
        "description": "腾讯内部 AG-UI 协议 (knot.woa.com)。",
        "fields": ["base_url", "api_key", "default_model",
                   "agent_id", "knot_user", "workspace_uuid"],
    },
    {
        "type": "custom_openai",
        "label": "Custom OpenAI-compatible",
        "icon": "🧩",
        "description": "本地 Ollama / LM Studio / vLLM 等任意兼容端点。",
        "fields": ["base_url", "api_key", "default_model"],
    },
]


def list_provider_types() -> List[Dict[str, Any]]:
    return list(PROVIDER_META)


def build_provider(connection: Dict[str, Any]) -> BaseProvider:
    """Instantiate a provider from a (decrypted) connection dict."""
    ptype = (connection.get("type") or "").strip()
    cls = PROVIDER_CLASSES.get(ptype)
    if cls is None:
        raise ValueError(f"unknown provider type: {ptype!r}")
    return cls(
        base_url=connection.get("base_url") or "",
        api_key=connection.get("api_key") or "",
        default_model=connection.get("default_model") or "",
        extra=connection.get("extra") or {},
    )
