"""Send a message to you: by email (SMTP) or Telegram. Secrets come from env only."""

from __future__ import annotations

import os
import smtplib
import ssl
from email.message import EmailMessage
from typing import Protocol

import httpx
from jobradar_core.config import AppConfig

TELEGRAM_LIMIT = 4000  # the Bot API allows 4096 characters per message


class NotifyError(RuntimeError):
    """Sending failed; the message says why in plain words."""


class Notifier(Protocol):
    name: str

    def send(self, subject: str, text: str, html: str | None = None) -> None: ...


class EmailNotifier:
    name = "email"

    def __init__(
        self, host: str, port: int, username: str, password: str, to: str, timeout: float = 20
    ) -> None:
        self.host, self.port, self.username = host, port, username
        self.password, self.to, self.timeout = password, to, timeout

    def send(self, subject: str, text: str, html: str | None = None) -> None:
        if not (self.username and self.password and self.to):
            raise NotifyError(
                "Email isn't set up: add your address in Settings > Email and the app password "
                "in .env (JOBRADAR_IMAP_PASSWORD)."
            )
        msg = EmailMessage()
        msg["Subject"], msg["From"], msg["To"] = subject, self.username, self.to
        msg.set_content(text)
        if html:
            msg.add_alternative(html, subtype="html")
        try:
            with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as smtp:
                smtp.starttls(context=ssl.create_default_context())
                smtp.login(self.username, self.password)
                smtp.send_message(msg)
        except smtplib.SMTPAuthenticationError as e:
            raise NotifyError(
                "The mail server refused the login. For Gmail, use an app password, not your "
                "account password."
            ) from e
        except (OSError, smtplib.SMTPException) as e:
            raise NotifyError(f"Couldn't send the email ({type(e).__name__}: {e})"[:300]) from e


class TelegramNotifier:
    name = "telegram"
    API = "https://api.telegram.org"

    def __init__(self, token: str, chat_id: str, client: httpx.Client | None = None) -> None:
        self.token, self.chat_id = token, chat_id
        self.client = client or httpx.Client(timeout=20)

    def send(self, subject: str, text: str, html: str | None = None) -> None:
        if not (self.token and self.chat_id):
            raise NotifyError(
                "Telegram isn't set up: put the bot token in .env (JOBRADAR_TELEGRAM_TOKEN) and "
                "your chat id in Settings."
            )
        body = f"{subject}\n\n{text}"
        if len(body) > TELEGRAM_LIMIT:
            body = body[: TELEGRAM_LIMIT - 20].rstrip() + "\n… (shortened)"
        try:
            r = self.client.post(
                f"{self.API}/bot{self.token}/sendMessage",
                json={"chat_id": self.chat_id, "text": body, "disable_web_page_preview": True},
            )
        except httpx.HTTPError as e:
            raise NotifyError(f"Couldn't reach Telegram ({type(e).__name__})") from e
        if r.status_code != 200:
            try:
                why = r.json().get("description", "")
            except ValueError:
                why = ""
            # never echo the URL: it contains the bot token
            raise NotifyError(f"Telegram refused the message ({r.status_code} {why})".strip())


def notifier_from_config(cfg: AppConfig, email_password: str | None = None) -> Notifier:
    n = cfg.notify
    if n.channel == "telegram":
        return TelegramNotifier(os.environ.get(n.telegram_token_env, ""), n.telegram_chat_id)
    return EmailNotifier(
        n.smtp_host,
        n.smtp_port,
        cfg.email.username,
        email_password or os.environ.get(cfg.email.password_env, ""),
        n.email_to or cfg.email.username,
    )
