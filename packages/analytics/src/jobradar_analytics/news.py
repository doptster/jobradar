"""What changed since your last visit: saved jobs that closed and salaries that appeared or
changed. (New matches and new Apply-now picks are counted by the caller with its filters.)"""

from __future__ import annotations

from datetime import UTC, datetime

from jobradar_core.models import Application, ApplicationStatus, Job, SalaryRange
from pydantic import BaseModel

#: Applications that are over: a closed posting no longer matters for these.
DONE = {
    ApplicationStatus.ACCEPTED,
    ApplicationStatus.REJECTED,
    ApplicationStatus.WITHDRAWN,
    ApplicationStatus.GHOSTED,
}


class JobRef(BaseModel):
    fingerprint: str
    title: str
    company: str


class SalaryChange(JobRef):
    before: SalaryRange | None  # None = no salary was listed before
    after: SalaryRange | None  # None = the salary was removed


def _aware(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def _ref(j: Job) -> dict[str, str]:
    return {"fingerprint": j.fingerprint, "title": j.title, "company": j.company}


def closed_saved(apps: list[Application], jobs: dict[str, Job], since: datetime) -> list[JobRef]:
    """Jobs on your board (still in play) whose posting closed after `since`."""
    out = []
    for a in apps:
        j = jobs.get(a.job_fingerprint)
        if a.status in DONE or j is None or j.active or j.closed_at is None:
            continue
        if _aware(j.closed_at) > _aware(since):
            out.append(JobRef(**_ref(j)))
    return out


def salary_changes(jobs: list[Job], since: datetime) -> list[SalaryChange]:
    """Active jobs whose listed salary was added or changed after `since`."""
    out = [
        SalaryChange(**_ref(j), before=j.prev_salary, after=j.salary)
        for j in jobs
        if j.active and j.salary_changed_at and _aware(j.salary_changed_at) > _aware(since)
    ]
    return sorted(out, key=lambda c: (c.company, c.title))
