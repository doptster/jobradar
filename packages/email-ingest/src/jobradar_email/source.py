"""`email_alerts` JobSource: job-alert emails you already receive, read via IMAP.

Covers boards without public APIs (JobStreet, LinkedIn) legitimately: you subscribe to
their alerts, JobRadar reads the alert emails in your mailbox (read-only).

    sources: { email_alerts: { enabled: true } }   # mailbox settings under `email:`
"""

from __future__ import annotations

import os
from collections.abc import Iterator

from jobradar_core.models import RawJob, SearchQuery

from .alerts import parse_alert
from .classify import ALERT_SENDERS, classify_rules
from .imap import ImapMailbox
from .models import EmailKind


class EmailAlertSource:
    name = "email_alerts"
    version = "0.1.0"
    supports_query = False

    def __init__(
        self,
        host: str | None = None,
        username: str | None = None,
        password_env: str = "JOBRADAR_IMAP_PASSWORD",
        password: str | None = None,  # saved in Settings; the env var is the fallback
        folder: str = "INBOX",
        since_days: int = 21,
        mailbox: ImapMailbox | None = None,
        **_: object,
    ) -> None:
        self.since_days = since_days
        if mailbox is None:
            password = password or os.environ.get(password_env, "")
            if not (host and username and password):
                raise ValueError(
                    f"email_alerts needs email.host, email.username and ${password_env}"
                )
            mailbox = ImapMailbox(host, username, password, folder)
        self.mailbox = mailbox

    def search(self, query: SearchQuery) -> Iterator[RawJob]:
        # only alert senders are opened; nothing else in the mailbox is downloaded
        alerts_only = lambda _n, addr, _s: bool(ALERT_SENDERS.search(addr))  # noqa: E731
        for m in self.mailbox.fetch(since_days=self.since_days, wanted=alerts_only):
            if classify_rules(m).kind is EmailKind.JOB_ALERT:
                yield from parse_alert(m)
