"""OpenAI-compatible chat completions over plain HTTP: OpenAI and local Ollama.

Kept dependency-free (httpx) so self-hosters can run fully local with Ollama.
"""

from __future__ import annotations

import os
from typing import Any

import httpx
from jobradar_core.contracts import LLMMessage

from .errors import LLMError, LLMNotConfigured


class OpenAICompatibleProvider:
    name = "openai-compatible"
    default_base = "https://api.openai.com/v1"
    default_model = "gpt-4o-mini"
    needs_key = True

    def __init__(
        self,
        model: str | None = None,
        base_url: str | None = None,
        api_key_env: str = "OPENAI_API_KEY",
        timeout: float = 120,
        client: httpx.Client | None = None,
        **_: object,
    ) -> None:
        self.model = model or self.default_model
        self.base = (base_url or self.default_base).rstrip("/")
        self.key = os.environ.get(api_key_env, "")
        if self.needs_key and not self.key:
            raise LLMNotConfigured(f"{api_key_env} is not set")
        self.c = client or httpx.Client(timeout=timeout)

    def complete(
        self,
        messages: list[LLMMessage],
        *,
        system: str | None = None,
        max_tokens: int = 16000,
        json_schema: dict[str, object] | None = None,
    ) -> str:
        msgs: list[dict[str, Any]] = [{"role": "system", "content": system}] if system else []
        msgs += [m.model_dump() for m in messages]
        body: dict[str, Any] = {"model": self.model, "messages": msgs, "max_tokens": max_tokens}
        if json_schema is not None:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "output", "schema": json_schema, "strict": True},
            }
        headers = {"Authorization": f"Bearer {self.key}"} if self.key else {}
        try:
            r = self.c.post(f"{self.base}/chat/completions", json=body, headers=headers)
            r.raise_for_status()
            content = r.json()["choices"][0]["message"]["content"]
        except (httpx.HTTPError, KeyError, IndexError) as e:
            raise LLMError(f"{self.name}: {e}") from e
        return str(content or "")


class OpenAIProvider(OpenAICompatibleProvider):
    name = "openai"


class OllamaProvider(OpenAICompatibleProvider):
    name = "ollama"
    default_base = "http://localhost:11434/v1"
    default_model = "llama3.1"
    needs_key = False
