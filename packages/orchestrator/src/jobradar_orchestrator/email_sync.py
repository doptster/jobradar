"""Mailbox sync: classify new emails and record *suggested* tracker updates.

Nothing is changed in the tracker here. Suggestions wait in the inbox until the user
accepts or dismisses them (`accept_suggestion`).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from jobradar_core.config import AppConfig
from jobradar_core.models import (
    ApplicationStatus,
    Country,
    Job,
    StatusTransition,
    utcnow,
)
from jobradar_storage import ApplicationRepo, DocumentRepo, JobRepo
from jobradar_storage.db import EmailEventRow
from sqlalchemy import select
from sqlalchemy.orm import Session

from .applied_with import SUBMITTED, record_applied_with

log = logging.getLogger(__name__)


@dataclass
class SyncResult:
    checked: int = 0  # emails whose sender and subject were looked at
    fetched: int = 0  # emails opened (looked job-related)
    new: int = 0
    suggestions: int = 0
    alerts: int = 0
    errors: list[str] = field(default_factory=list)


def mailbox_from_config(cfg: AppConfig, s: Session | None = None) -> Any:
    from jobradar_email import ImapMailbox
    from jobradar_storage import email_password

    e = cfg.email
    password = email_password(cfg, s)
    if not (e.host and e.username and password):
        raise ValueError(
            "set your email address and the app password (Settings > Email, or "
            f"${e.password_env} in .env)"
        )
    return ImapMailbox(e.host, e.username, password, e.folder)


def sync_mailbox(cfg: AppConfig, s: Session, mailbox: Any = None, llm: Any = None) -> SyncResult:
    from jobradar_email import EmailKind, classify, looks_job_related, suggest

    res = SyncResult()
    mailbox = mailbox or mailbox_from_config(cfg, s)
    docs = DocumentRepo(s)
    since_uid = int((docs.latest("email_checkpoint") or {}).get("uid", 0))
    apps = ApplicationRepo(s).list()
    jobs = JobRepo(s).get_many([a.job_fingerprint for a in apps])
    companies = sorted({j.company for j in jobs.values()})
    wanted = (
        (lambda n, a, subj: looks_job_related(n, a, subj, companies))
        if cfg.email.job_mail_only
        else None
    )
    msgs = mailbox.fetch(since_uid=since_uid, since_days=cfg.email.since_days, wanted=wanted)
    res.fetched = len(msgs)
    res.checked = int(getattr(mailbox, "checked", 0) or len(msgs))
    seen = set(
        s.scalars(
            select(EmailEventRow.message_id).where(
                EmailEventRow.message_id.in_([m.message_id for m in msgs])
            )
        )
    )
    for m in msgs:
        if m.message_id in seen:
            continue
        c = classify(m, llm if cfg.email.use_llm else None)
        if c.kind is EmailKind.OTHER:
            continue
        sug = suggest(m, c, apps, jobs)
        state = "pending" if sug else "info"
        res.new += 1
        res.suggestions += bool(sug)
        res.alerts += c.kind is EmailKind.JOB_ALERT
        s.add(
            EmailEventRow(
                message_id=m.message_id,
                uid=m.uid,
                received_at=m.date,
                sender=f"{m.from_name} <{m.from_addr}>"[:300],
                subject=m.subject,
                kind=c.kind.value,
                company=c.company,
                role=c.role,
                application_id=sug.application_id if sug else None,
                proposed_status=sug.proposed_status.value if sug else None,
                reason=sug.reason if sug else None,
                confidence=c.confidence,
                state=state,
            )
        )
    last = max([m.uid for m in msgs] + [int(getattr(mailbox, "last_uid", 0) or 0)])
    if last > since_uid:
        docs.save("email_checkpoint", {"uid": last, "at": utcnow().isoformat()})
    s.commit()
    return res


def accept_suggestion(s: Session, event_id: int) -> str:
    """Apply a pending suggestion. Returns the application id."""
    ev = s.get(EmailEventRow, event_id)
    if ev is None or ev.state != "pending" or not ev.proposed_status:
        raise KeyError(event_id)
    to = ApplicationStatus(ev.proposed_status)
    apps = ApplicationRepo(s)
    note = f"From email: {ev.subject[:120]}"
    if ev.application_id and (app := apps.get(ev.application_id)):
        # the email is the evidence, so jumps (e.g. applied -> offer) are allowed here
        apps.save_transition(
            app.id, StatusTransition(from_status=app.status, to_status=to, note=note)
        )
        app_id = app.id
        if to in SUBMITTED:
            record_applied_with(s, app.id, app.job_fingerprint)
    else:
        # applied outside JobRadar: create a placeholder job so it shows on the board
        job = Job(
            title=ev.role or "Role (from email)",
            company=ev.company or ev.sender,
            url="",
            country=Country.OTHER,
            sources=[f"email:{ev.message_id}"],
            active=False,
        )
        JobRepo(s).upsert(job)
        app_id = apps.create(job.fingerprint, to).id
    ev.state, ev.application_id = "accepted", app_id
    s.commit()
    from jobradar_core.events import StatusChanged, bus

    bus.publish(
        StatusChanged(application_id=app_id, job_fingerprint="", from_status=None, to_status=to)
    )
    return app_id


def dismiss_suggestion(s: Session, event_id: int) -> None:
    ev = s.get(EmailEventRow, event_id)
    if ev is None:
        raise KeyError(event_id)
    ev.state = "dismissed"
    s.commit()
