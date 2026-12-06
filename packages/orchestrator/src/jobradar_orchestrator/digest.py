"""Weekly digest: what changed, in one message to you (email or Telegram).

Sent after the scheduled crawl, at most once per week. It covers what happened since the
last digest:
- new Apply-now picks (with why) and how many new matching jobs arrived
- reminders due (follow-ups, interviews, likely ghosting)
- saved jobs whose posting closed, and listed salaries that changed
- job boards found for companies you've seen
- your Apply-now picks and tracked jobs that look hard to fill

Nothing new means nothing is sent.
"""

from __future__ import annotations

import html as h
from datetime import UTC, datetime, timedelta
from typing import Any

from jobradar_analytics import closed_saved, salary_changes, top_picks
from jobradar_analytics.news import JobRef, SalaryChange
from jobradar_core import registry
from jobradar_core.config import AppConfig
from jobradar_core.models import Job, company_key, urgency, utcnow
from jobradar_storage import ApplicationRepo, DocumentRepo, JobRepo
from jobradar_storage.repositories import JobFilter
from jobradar_tracker import Reminder, reminders
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .boards import BoardSuggestion, suggestions

KIND = "digest_sent"
FIRST_WINDOW = timedelta(days=7)  # the first digest looks back a week


class Line(BaseModel):
    text: str
    href: str | None = None  # path inside JobRadar, e.g. /jobs/<fp>


class Section(BaseModel):
    title: str
    lines: list[Line]


class Digest(BaseModel):
    since: datetime
    subject: str
    sections: list[Section]
    text: str
    html: str

    @property
    def empty(self) -> bool:
        return not self.sections


class SendResult(BaseModel):
    sent: bool
    reason: str  # in plain words, for Settings and the worker log


def _aware(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def _fit_impl(cfg: AppConfig) -> str | None:
    try:
        cls = registry.load("fit_scorer", cfg.modules.fit_scorer.impl)
    except registry.PluginNotFound:
        return None
    return f"{cls.name}@{cls.version}"


def _money(sc: SalaryChange) -> str:
    def one(r: Any) -> str:
        if r is None:
            return "none"
        cur = r.original_currency or r.currency
        lo = r.original_min if r.original_min is not None else r.min
        hi = r.original_max if r.original_max is not None else r.max
        return f"{cur} {', '.join(f'{x / 1000:.1f}k' for x in (lo, hi) if x is not None)}"

    return f"{one(sc.before)} → {one(sc.after)}"


def compose(
    *,
    since: datetime,
    picks: list[tuple[Job, str]],
    new_matches: int,
    due: list[Reminder],
    closed: list[JobRef],
    salaries: list[SalaryChange],
    boards: list[BoardSuggestion],
    hard: list[tuple[Job, str]],
    base_url: str = "",
) -> Digest:
    """Build the message from already-gathered facts (pure; easy to test)."""
    sections: list[Section] = []
    if picks:
        sections.append(
            Section(
                title="Apply now",
                lines=[
                    Line(text=f"{j.title} at {j.company}: {why}", href=f"/jobs/{j.fingerprint}")
                    for j, why in picks
                ],
            )
        )
    if due:
        sections.append(
            Section(
                title="To do",
                lines=[Line(text=r.text, href=f"/tracker/{r.application_id}") for r in due],
            )
        )
    if closed:
        sections.append(
            Section(
                title="Closed",
                lines=[Line(text=f"{c.title} at {c.company} is no longer posted") for c in closed],
            )
        )
    if salaries:
        sections.append(
            Section(
                title="Salary changes",
                lines=[
                    Line(
                        text=f"{c.title} at {c.company}: {_money(c)}", href=f"/jobs/{c.fingerprint}"
                    )
                    for c in salaries[:8]
                ],
            )
        )
    if boards:
        sections.append(
            Section(
                title="Job boards found",
                lines=[
                    Line(
                        text=f"{b.company} has {b.jobs} open jobs on {b.ats.title()}: watch it?",
                        href="/settings#boards-found",
                    )
                    for b in boards
                ],
            )
        )
    if hard:
        sections.append(
            Section(
                title="Hard to fill",
                lines=[
                    Line(text=f"{j.title} at {j.company}: {label}", href=f"/jobs/{j.fingerprint}")
                    for j, label in hard
                ],
            )
        )
    head = [f"{n} {t}" for n, t in ((len(picks), "to apply to"), (len(due), "to do")) if n]
    subject = "JobRadar this week: " + (", ".join(head) if head else "what changed")
    intro = (
        f"{new_matches} new matching job{'s' if new_matches != 1 else ''} since {since:%d %b}."
        if new_matches
        else f"No new matching jobs since {since:%d %b}."
    )
    base = base_url.rstrip("/")

    def link(line: Line) -> str:
        return f"{base}{line.href}" if base and line.href else ""

    text_parts = [intro]
    html_parts = [f"<p>{h.escape(intro)}</p>"]
    for sec in sections:
        text_parts.append(f"\n{sec.title}")
        text_parts += [f"- {ln.text}" + (f"\n  {link(ln)}" if link(ln) else "") for ln in sec.lines]
        items = "".join(
            f'<li><a href="{h.escape(link(ln))}">{h.escape(ln.text)}</a></li>'
            if link(ln)
            else f"<li>{h.escape(ln.text)}</li>"
            for ln in sec.lines
        )
        html_parts.append(f"<h3>{h.escape(sec.title)}</h3><ul>{items}</ul>")
    if base:
        text_parts.append(f"\nOpen JobRadar: {base}/")
        html_parts.append(f'<p><a href="{h.escape(base)}/">Open JobRadar</a></p>')
    return Digest(
        since=since,
        subject=subject,
        sections=sections,
        text="\n".join(text_parts),
        html=f'<div style="font-family:sans-serif;max-width:640px">{"".join(html_parts)}</div>',
    )


def last_sent(s: Session) -> datetime | None:
    doc = DocumentRepo(s).latest(KIND) or {}
    return _aware(datetime.fromisoformat(doc["at"])) if doc.get("at") else None


def gather(cfg: AppConfig, s: Session, now: datetime, base_url: str = "") -> Digest:
    """Everything since the last digest (or the last week, the first time)."""
    since = last_sent(s) or (now - FIRST_WINDOW)
    repo = JobRepo(s)
    impl = _fit_impl(cfg)
    apps = ApplicationRepo(s).list()
    tracked_fps = {a.job_fingerprint for a in apps}
    # Apply-now picks first found since then
    rule = cfg.search.top_picks.min_fit
    scored, _ = repo.search_scored(
        JobFilter(min_fit=rule, fit_impl=impl, sort="fit", limit=500, seen_after=since)
    )
    by_fp = {x.job.fingerprint: x.job for x in scored}
    picks = [
        (by_fp[p.fingerprint], p.why)
        for p in top_picks([(x.job, x.fit) for x in scored], cfg.search, tracked_fps, now)
    ]
    _, new_matches = repo.search_scored(JobFilter(fit_impl=impl, limit=1, seen_after=since))
    jobs = repo.get_many(list(tracked_fps))
    companies = {a.id: jobs[a.job_fingerprint].company for a in apps if a.job_fingerprint in jobs}
    t = cfg.tracker
    due = [
        r
        for r in reminders(apps, companies, now.date(), t.follow_up_days, t.ghost_days)
        if r.due <= now.date() + timedelta(days=1)
    ]
    # hard to fill: among your picks and the jobs you track (active)
    usual = repo.usual_weeks(now)
    hard: list[tuple[Job, str]] = []
    for j in [p for p, _ in picks] + [j for j in jobs.values() if j.active]:
        u = urgency(j, now, usual.get(company_key(j.company), usual.get("")))
        if u and all(j.fingerprint != x.fingerprint for x, _ in hard):
            hard.append((j, u.label))
    return compose(
        since=since,
        picks=picks,
        new_matches=new_matches,
        due=due,
        closed=closed_saved(apps, jobs, since),
        salaries=[c for c in salary_changes(repo.all(), since) if c.fingerprint in tracked_fps]
        or salary_changes(list(by_fp.values()), since),
        boards=suggestions(cfg, s),
        hard=hard[:5],
        base_url=base_url,
    )


def send_digest(
    cfg: AppConfig,
    s: Session,
    now: datetime | None = None,
    notifier: Any = None,
    force: bool = False,
    base_url: str = "",
) -> SendResult:
    """Send this week's digest unless it's off, already sent this week, or there's nothing new.
    `force` (the Settings test button) skips those checks."""
    from jobradar_notify import NotifyError, notifier_from_config
    from jobradar_storage import email_password

    now = now or utcnow()
    if not force:
        if not cfg.notify.enabled:
            return SendResult(sent=False, reason="The weekly digest is off.")
        prev = last_sent(s)
        if prev and prev.isocalendar()[:2] == now.isocalendar()[:2]:
            return SendResult(sent=False, reason="Already sent this week.")
    d = gather(cfg, s, now, base_url)
    if d.empty and not force:
        return SendResult(sent=False, reason="Nothing new since the last digest.")
    try:
        (notifier or notifier_from_config(cfg, email_password(cfg, s))).send(
            d.subject, d.text, d.html
        )
    except NotifyError as e:
        return SendResult(sent=False, reason=str(e))
    if not force:
        DocumentRepo(s).save(KIND, {"at": now.isoformat()})
        s.commit()
    return SendResult(sent=True, reason=f"Sent: {d.subject}")
