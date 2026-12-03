"""Tracker reminders: follow up when there's been no reply, interviews today or tomorrow,
your own follow-up dates, and a nudge to mark long-silent applications as ghosted (you confirm;
nothing moves automatically)."""

from __future__ import annotations

from datetime import UTC, date, datetime

from jobradar_core.models import Application, ApplicationStatus
from pydantic import BaseModel

WAITING = {ApplicationStatus.APPLIED, ApplicationStatus.SCREENING}


class Reminder(BaseModel):
    application_id: str
    kind: str  # interview | follow_up_due | no_reply | ghosted
    text: str
    due: date
    suggest_status: ApplicationStatus | None = None


def _aware(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=UTC)  # some databases drop the zone


def last_activity(a: Application) -> datetime:
    times = [a.created_at, *(t.at for t in a.history), *(e.at for e in a.log)]
    return max(_aware(t) for t in times)


def reminders(
    apps: list[Application],
    companies: dict[str, str],
    today: date,
    follow_up_days: int = 7,
    ghost_days: int = 21,
) -> list[Reminder]:
    """`companies` maps application id → company name, for the text."""
    out: list[Reminder] = []
    for a in apps:
        who = companies.get(a.id, "the company")
        for e in a.log:
            if e.kind == "interview" and e.on in {today, date.fromordinal(today.toordinal() + 1)}:
                when = "today" if e.on == today else "tomorrow"
                out.append(
                    Reminder(
                        application_id=a.id,
                        kind="interview",
                        text=f"Interview with {who} {when}. Open its prep.",
                        due=e.on,
                    )
                )
        if a.follow_up_on and a.follow_up_on <= today:
            out.append(
                Reminder(
                    application_id=a.id,
                    kind="follow_up_due",
                    text=f"Follow up with {who} (you set this for {a.follow_up_on:%d %b}).",
                    due=a.follow_up_on,
                )
            )
        if a.status in WAITING:
            quiet = (today - last_activity(a).date()).days
            if quiet >= ghost_days:
                out.append(
                    Reminder(
                        application_id=a.id,
                        kind="ghosted",
                        text=f"Nothing from {who} in {quiet} days. Mark it as ghosted?",
                        due=today,
                        suggest_status=ApplicationStatus.GHOSTED,
                    )
                )
            elif quiet >= follow_up_days and not a.follow_up_on:
                out.append(
                    Reminder(
                        application_id=a.id,
                        kind="no_reply",
                        text=f"No reply from {who} in {quiet} days. Worth a short follow-up?",
                        due=today,
                    )
                )
    order = {"interview": 0, "follow_up_due": 1, "no_reply": 2, "ghosted": 3}
    return sorted(out, key=lambda r: (order[r.kind], r.due))
