"""Claude via the official Anthropic SDK (default provider).

- Model defaults to Claude Opus 5.5; override with `llm.model` in config.
- `json_schema` uses structured outputs (`output_config.format`), so the reply is
  guaranteed-valid JSON text.
- Server-side refusal fallbacks are enabled ("default" routing) so a policy decline is
  retried on a fallback model inside the same call; a final refusal raises LLMRefusal.
"""

from __future__ import annotations

import os
from typing import Any

import anthropic
from jobradar_core.contracts import LLMMessage

from .errors import LLMError, LLMNotConfigured, LLMRefusal

DEFAULT_MODEL = "claude-opus-5-5"
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class ClaudeProvider:
    name = "claude"

    def __init__(
        self,
        model: str | None = None,
        api_key_env: str = "ANTHROPIC_API_KEY",
        effort: str = "high",
        client: Any = None,
        **_: object,
    ) -> None:
        self.model = model or DEFAULT_MODEL
        self.effort = effort
        if client is None:
            key = os.environ.get(api_key_env)
            client = anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()
        self.client = client

    def complete(
        self,
        messages: list[LLMMessage],
        *,
        system: str | None = None,
        max_tokens: int = 16000,
        json_schema: dict[str, object] | None = None,
    ) -> str:
        output_config: dict[str, Any] = {"effort": self.effort}
        if json_schema is not None:
            output_config["format"] = {"type": "json_schema", "schema": json_schema}
        kwargs: dict[str, Any] = {
            "model": self.model,
            "max_tokens": max_tokens,
            "messages": [m.model_dump() for m in messages],
            "output_config": output_config,
            "betas": [FALLBACK_BETA],
            "fallbacks": "default",
        }
        if system:
            kwargs["system"] = system
        try:
            resp = self.client.beta.messages.create(**kwargs)
        except anthropic.AuthenticationError as e:
            raise LLMNotConfigured("Anthropic API key missing or invalid") from e
        except anthropic.APIConnectionError as e:
            raise LLMError(f"cannot reach Anthropic API: {e}") from e
        except anthropic.APIStatusError as e:
            raise LLMError(f"Anthropic API error {e.status_code}: {e.message}") from e
        if resp.stop_reason == "refusal":
            raise LLMRefusal("the model declined this request")
        text = "".join(b.text for b in resp.content if getattr(b, "type", None) == "text")
        if resp.stop_reason == "max_tokens":
            raise LLMError("response truncated (max_tokens); raise max_tokens")
        return text
