"""LLM providers behind `jobradar_core.contracts.LLMProvider`."""

from __future__ import annotations

import json
from typing import Any

from jobradar_core import registry
from jobradar_core.config import LLMConfig
from jobradar_core.contracts import LLMMessage, LLMProvider

from .errors import LLMError, LLMNotConfigured, LLMRefusal


def provider_from_config(cfg: LLMConfig) -> LLMProvider:
    opts: dict[str, Any] = {"model": cfg.model, "api_key_env": cfg.api_key_env}
    if cfg.base_url:
        opts["base_url"] = cfg.base_url
    provider: LLMProvider = registry.create("llm", cfg.provider, **opts)
    return provider


def ask_json(
    llm: LLMProvider,
    prompt: str,
    schema: dict[str, Any],
    *,
    system: str | None = None,
    max_tokens: int = 16000,
) -> Any:
    """One user turn -> parsed JSON matching `schema` (structured outputs)."""
    text = llm.complete(
        [LLMMessage(role="user", content=prompt)],
        system=system,
        max_tokens=max_tokens,
        json_schema=schema,
    )
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise LLMError(f"model returned invalid JSON: {text[:200]}") from e


__all__ = ["LLMError", "LLMNotConfigured", "LLMRefusal", "ask_json", "provider_from_config"]
