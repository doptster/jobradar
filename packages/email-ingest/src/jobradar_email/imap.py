"""Read-only IMAP reader (Gmail with an app password, Outlook, Fastmail, ...).

The mailbox is opened with EXAMINE (read-only): JobRadar never marks, moves or deletes.
"""

from __future__ import annotations

import contextlib
import email
import email.policy
import imaplib
import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage as StdEmail
from email.utils import parseaddr, parsedate_to_datetime
from html import unescape

from .models import EmailMessage

_TAG = re.compile(r"<(script|style)[^>]*>.*?</\1>|<[^>]+>", re.S | re.I)
_BLOCK = re.compile(r"</?(p|div|br|li|tr|h[1-6]|table)[^>]*>", re.I)


def html_to_text(h: str) -> str:
    h = _BLOCK.sub("\n", h)
    t = unescape(_TAG.sub(" ", h))
    return re.sub(r"[ \t\xa0]+", " ", re.sub(r"\n\s*\n+", "\n", t)).strip()


def parse_message(uid: int, raw: bytes) -> EmailMessage:
    msg: StdEmail = email.message_from_bytes(raw, policy=email.policy.default)
    name, addr = parseaddr(str(msg.get("From", "")))
    text_part = msg.get_body(preferencelist=("plain",))
    html_part = msg.get_body(preferencelist=("html",))
    html = html_part.get_content() if html_part else ""
    text = text_part.get_content() if text_part else html_to_text(html)
    try:
        date = parsedate_to_datetime(str(msg.get("Date")))
    except (TypeError, ValueError):
        date = datetime.now(UTC)
    return EmailMessage(
        uid=uid,
        message_id=str(msg.get("Message-ID", f"uid-{uid}")).strip(),
        from_name=name,
        from_addr=addr.lower(),
        subject=str(msg.get("Subject", "")),
        date=date if date.tzinfo else date.replace(tzinfo=UTC),
        text=text,
        html=html,
    )


class ImapMailbox:
    def __init__(
        self,
        host: str,
        username: str,
        password: str,
        folder: str = "INBOX",
        port: int = 993,
        connect: Callable[..., imaplib.IMAP4] | None = None,
    ) -> None:
        self.host, self.username, self.password = host, username, password
        self.folder, self.port = folder, port
        self._connect = connect or (lambda h, p: imaplib.IMAP4_SSL(h, p))

    def test(self) -> int:
        """Log in and return the number of messages in the folder."""
        conn = self._connect(self.host, self.port)
        try:
            conn.login(self.username, self.password)
            typ, data = conn.select(self.folder, readonly=True)
            return int(data[0] or 0) if typ == "OK" else 0
        finally:
            with contextlib.suppress(Exception):
                conn.logout()

    def fetch(
        self, since_uid: int = 0, since_days: int = 30, limit: int = 500
    ) -> list[EmailMessage]:
        """Messages newer than `since_uid` (and within `since_days`), oldest first."""
        conn = self._connect(self.host, self.port)
        try:
            conn.login(self.username, self.password)
            conn.select(self.folder, readonly=True)
            since = (datetime.now(UTC) - timedelta(days=since_days)).strftime("%d-%b-%Y")
            typ, data = conn.uid("SEARCH", None, f"(SINCE {since})")  # type: ignore[arg-type]
            uids = [int(u) for u in (data[0] or b"").split() if int(u) > since_uid][-limit:]
            out: list[EmailMessage] = []
            for uid in uids:
                typ, parts = conn.uid("FETCH", str(uid), "(BODY.PEEK[])")
                raw = next((p[1] for p in parts if isinstance(p, tuple)), None)
                if typ == "OK" and isinstance(raw, bytes):
                    out.append(parse_message(uid, raw))
            return out
        finally:
            with contextlib.suppress(Exception):
                conn.logout()
