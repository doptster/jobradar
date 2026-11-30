"""Turn classified emails into *suggested* tracker updates (never applied automatically)."""

from __future__ import annotations

from jobradar_core.models import Application, Job, company_key
from jobradar_core.models import ApplicationStatus as S
from pydantic import BaseModel

from .models import Classification, EmailKind, EmailMessage

PROPOSED = {
    EmailKind.APPLICATION_RECEIVED: S.APPLIED,
    EmailKind.ASSESSMENT: S.SCREENING,
    EmailKind.INTERVIEW: S.INTERVIEWING,
    EmailKind.REJECTION: S.REJECTED,
    EmailKind.OFFER: S.OFFER,
}
_ORDER = [S.SAVED, S.APPLYING, S.APPLIED, S.SCREENING, S.INTERVIEWING, S.OFFER, S.ACCEPTED]


class Suggestion(BaseModel):
    message_id: str
    kind: EmailKind
    company: str | None
    role: str | None
    application_id: str | None  # None -> offer to start tracking it
    proposed_status: S
    reason: str
    subject: str
    received_at: str
    confidence: float


def match_application(
    c: Classification, apps: list[Application], jobs: dict[str, Job]
) -> Application | None:
    if not c.company:
        return None
    key = company_key(c.company)
    candidates = [
        a
        for a in apps
        if a.job_fingerprint in jobs
        and (
            company_key(jobs[a.job_fingerprint].company) == key
            or key in company_key(jobs[a.job_fingerprint].company).split()
            or company_key(jobs[a.job_fingerprint].company) in key.split()
        )
    ]
    if len(candidates) > 1 and c.role:
        role = c.role.lower()
        best = [
            a
            for a in candidates
            if role in jobs[a.job_fingerprint].title.lower()
            or jobs[a.job_fingerprint].title.lower() in role
        ]
        candidates = best or candidates
    # prefer the most recently active application at that company
    return max(
        candidates, key=lambda a: a.history[-1].at if a.history else a.created_at, default=None
    )


def suggest(
    m: EmailMessage, c: Classification, apps: list[Application], jobs: dict[str, Job]
) -> Suggestion | None:
    to = PROPOSED.get(c.kind)
    if to is None:
        return None
    app = match_application(c, apps, jobs)
    if app is not None:
        if app.status == to:
            return None  # already there
        # don't propose moving backwards (e.g. a late "application received")
        if app.status in _ORDER and to in _ORDER and _ORDER.index(to) < _ORDER.index(app.status):
            return None
    what = {
        S.APPLIED: "confirmed your application",
        S.SCREENING: "sent an assessment",
        S.INTERVIEWING: "wants to interview you",
        S.REJECTED: "declined your application",
        S.OFFER: "made you an offer",
    }[to]
    who = c.company or m.from_name or m.from_addr
    return Suggestion(
        message_id=m.message_id,
        kind=c.kind,
        company=c.company,
        role=c.role,
        application_id=app.id if app else None,
        proposed_status=to,
        reason=f"{who} {what} (“{c.evidence[:60]}”)",
        subject=m.subject,
        received_at=m.date.isoformat(),
        confidence=c.confidence,
    )
