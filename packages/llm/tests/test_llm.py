from types import SimpleNamespace
from typing import Any

import httpx
import pytest
import respx
from jobradar_core.config import LLMConfig
from jobradar_core.contracts import LLMMessage, LLMProvider
from jobradar_llm import LLMRefusal, ask_json, provider_from_config
from jobradar_llm.claude import DEFAULT_MODEL, ClaudeProvider
from jobradar_llm.fake import FakeProvider
from jobradar_llm.openai_compat import OllamaProvider

MSG = [LLMMessage(role="user", content="hi")]


class FakeAnthropic:
    """Stands in for anthropic.Anthropic: records kwargs, returns a canned response."""

    def __init__(self, stop_reason: str = "end_turn", text: str = '{"a": 1}') -> None:
        self.kwargs: dict[str, Any] = {}
        resp = SimpleNamespace(
            stop_reason=stop_reason,
            content=[
                SimpleNamespace(type="thinking", thinking=""),
                SimpleNamespace(type="text", text=text),
            ],
        )
        create = lambda **kw: (self.kwargs.update(kw), resp)[1]  # noqa: E731
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=create))


def test_claude_request_shape_and_text_extraction() -> None:
    fake = FakeAnthropic()
    p = ClaudeProvider(client=fake)
    assert isinstance(p, LLMProvider)
    schema = {
        "type": "object",
        "properties": {"a": {"type": "integer"}},
        "required": ["a"],
        "additionalProperties": False,
    }
    assert ask_json(p, "x", schema, system="be brief") == {"a": 1}
    kw = fake.kwargs
    assert kw["model"] == DEFAULT_MODEL == "claude-opus-5-5"
    assert kw["output_config"]["format"] == {"type": "json_schema", "schema": schema}
    assert kw["fallbacks"] == "default" and kw["system"] == "be brief"
    assert "thinking" not in kw and "temperature" not in kw


def test_claude_refusal_raises() -> None:
    with pytest.raises(LLMRefusal):
        ClaudeProvider(client=FakeAnthropic(stop_reason="refusal")).complete(MSG)


@respx.mock
def test_ollama_openai_compatible() -> None:
    route = respx.post("http://localhost:11434/v1/chat/completions").respond(
        json={"choices": [{"message": {"content": "hello"}}]}
    )
    p = OllamaProvider()
    assert p.complete(MSG, system="s") == "hello"
    body = route.calls[0].request.content
    assert b'"role":"system"' in body.replace(b" ", b"") and b"llama3.1" in body
    respx.post("http://localhost:11434/v1/chat/completions").mock(
        side_effect=httpx.ConnectError("down")
    )


def test_fake_provider_minimal_json_and_matching() -> None:
    p = FakeProvider(responses={"cover": "Dear team"})
    assert p.complete([LLMMessage(role="user", content="write a cover letter")]) == "Dear team"
    schema = {
        "type": "object",
        "required": ["x", "y"],
        "properties": {"x": {"type": "array"}, "y": {"type": "string"}},
    }
    assert ask_json(p, "other", schema) == {"x": [], "y": ""}


def test_provider_from_config() -> None:
    p = provider_from_config(LLMConfig(provider="fake"))
    assert p.name == "fake"
