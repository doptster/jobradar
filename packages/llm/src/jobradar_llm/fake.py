"""Deterministic provider for tests and keyless demos.

`responses` maps a substring of the last user message to a reply; otherwise
`default` is returned. For JSON requests without a matching response it returns
the smallest object that satisfies the schema's required fields.
"""

from __future__ import annotations

import json
from typing import Any

from jobradar_core.contracts import LLMMessage


def _minimal(schema: dict[str, Any]) -> Any:
    t = schema.get("type")
    if t == "object":
        props = schema.get("properties", {})
        return {k: _minimal(props.get(k, {})) for k in schema.get("required", [])}
    if t == "array":
        return []
    if t in ("integer", "number"):
        return 0
    if t == "boolean":
        return False
    if "enum" in schema:
        return schema["enum"][0]
    return ""


class FakeProvider:
    name = "fake"

    def __init__(
        self, responses: dict[str, str] | None = None, default: str = "OK", **_: object
    ) -> None:
        self.responses = responses or {}
        self.default = default
        self.calls: list[dict[str, Any]] = []

    def complete(
        self,
        messages: list[LLMMessage],
        *,
        system: str | None = None,
        max_tokens: int = 16000,
        json_schema: dict[str, object] | None = None,
    ) -> str:
        self.calls.append({"messages": messages, "system": system, "json_schema": json_schema})
        last = messages[-1].content if messages else ""
        for needle, reply in self.responses.items():
            if needle in last:
                return reply
        if json_schema is not None:
            return json.dumps(_minimal(dict(json_schema)))
        return self.default
