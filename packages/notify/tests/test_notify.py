import json
import smtplib
from pathlib import Path
from typing import Any, ClassVar

import httpx
import pytest
from jobradar_core.config import load_config
from jobradar_notify import EmailNotifier, NotifyError, TelegramNotifier, notifier_from_config


class FakeSMTP:
    sent: ClassVar[list[Any]] = []
    fail_login = False

    def __init__(self, host: str, port: int, timeout: float) -> None:
        self.host, self.port = host, port

    def __enter__(self) -> "FakeSMTP":
        return self

    def __exit__(self, *a: object) -> None:
        pass

    def starttls(self, context: object) -> None:
        pass

    def login(self, user: str, pw: str) -> None:
        if self.fail_login:
            raise smtplib.SMTPAuthenticationError(535, b"bad")

    def send_message(self, msg: Any) -> None:
        FakeSMTP.sent.append(msg)


def test_email_sends_text_and_html_to_you(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    FakeSMTP.sent.clear()
    EmailNotifier("smtp.gmail.com", 587, "me@example.com", "app-pw", "me@example.com").send(
        "Subject", "Hello", "<p>Hello</p>"
    )
    msg = FakeSMTP.sent[0]
    assert msg["To"] == "me@example.com" and msg["Subject"] == "Subject"
    assert {p.get_content_type() for p in msg.iter_parts()} == {"text/plain", "text/html"}


def test_email_errors_are_plain_words(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    with pytest.raises(NotifyError, match="isn't set up"):
        EmailNotifier("h", 587, "", "", "").send("s", "t")
    FakeSMTP.fail_login = True
    try:
        with pytest.raises(NotifyError, match="app password"):
            EmailNotifier("h", 587, "me@example.com", "x", "me@example.com").send("s", "t")
    finally:
        FakeSMTP.fail_login = False


def test_telegram_posts_and_never_leaks_the_token() -> None:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        if json.loads(req.content)["chat_id"] == "bad":
            return httpx.Response(400, json={"ok": False, "description": "chat not found"})
        return httpx.Response(200, json={"ok": True})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    TelegramNotifier("123:SECRET", "42", client).send("Subj", "x" * 5000)
    body = json.loads(seen[0].content)
    assert body["chat_id"] == "42" and body["text"].startswith("Subj\n\n")
    assert len(body["text"]) <= 4000 and body["text"].endswith("(shortened)")
    with pytest.raises(NotifyError) as e:
        TelegramNotifier("123:SECRET", "bad", client).send("s", "t")
    assert "chat not found" in str(e.value) and "SECRET" not in str(e.value)


def test_notifier_from_config(monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = load_config(Path(__file__).parents[3] / "config" / "config.example.yaml")
    cfg.email.username = "me@example.com"
    monkeypatch.setenv("JOBRADAR_IMAP_PASSWORD", "pw")
    n = notifier_from_config(cfg)
    assert isinstance(n, EmailNotifier) and n.to == "me@example.com" and n.password == "pw"
    cfg.notify.channel = "telegram"
    cfg.notify.telegram_chat_id = "42"
    monkeypatch.setenv("JOBRADAR_TELEGRAM_TOKEN", "t")
    t = notifier_from_config(cfg)
    assert isinstance(t, TelegramNotifier) and (t.token, t.chat_id) == ("t", "42")
