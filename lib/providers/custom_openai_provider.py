# -*- coding: utf-8 -*-
"""
Custom OpenAI-compatible provider.

This is a thin alias of OpenAIProvider; we keep it as a separate `type_key`
so the UI can present it distinctly (no default base_url, encourages users
to type their own local/remote endpoint such as Ollama / LM Studio / vLLM).
"""
from .openai_provider import OpenAIProvider


class CustomOpenAIProvider(OpenAIProvider):
    type_key = "custom_openai"
