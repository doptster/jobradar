from __future__ import annotations

from datetime import datetime
from typing import Any

from jobradar_core.models import (
    Application,
    ApplicationStatus,
    FitScore,
    Ghost,
    Job,
    StatusTransition,
    Urgency,
    company_key,
    ghost,
    urgency,
    utcnow,
)
from pydantic import BaseModel, Field


class JobOut(Job):
    fit: FitScore | None = None
    application_id: str | None = None
    application_status: ApplicationStatus | None = None
    urgency: Urgency | None = None  # "Reposted 3x, open 9 weeks": looks hard to fill
    ghost: Ghost | None = None  # "May not be active", with its reasons


def with_urgency(
    out: JobOut, usual: dict[str, float], last_new: dict[str, datetime] | None = None
) -> JobOut:
    """Set `urgency`, judging how long it's been open against what's usual at that company
    (`usual` from JobRepo.usual_weeks), and `ghost` (`last_new` from
    JobRepo.company_last_new)."""
    now, key = utcnow(), company_key(out.company)
    out.urgency = urgency(out, now, usual.get(key, usual.get("")))
    if last_new is not None and out.active:
        out.ghost = ghost(out, now, last_new.get(key))
    return out


class JobPage(BaseModel):
    items: list[JobOut]
    total: int
    hidden: int = 0  # active jobs your Tuning hides (shown with show_hidden=true)


class JobSummary(BaseModel):
    fingerprint: str
    title: str
    company: str
    country: str
    city: str | None
    url: str
    fit: float | None


class ApplicationOut(Application):
    job: JobSummary | None = None
    allowed: list[ApplicationStatus] = Field(default_factory=list)


class ApplicationCreate(BaseModel):
    job_fingerprint: str
    status: ApplicationStatus = ApplicationStatus.SAVED


class TransitionIn(BaseModel):
    to: ApplicationStatus
    note: str | None = None


class NotesIn(BaseModel):
    notes: str


class BoardColumn(BaseModel):
    status: ApplicationStatus
    items: list[ApplicationOut]


class Board(BaseModel):
    columns: list[BoardColumn]


class CrawlRunOut(BaseModel):
    id: str
    started_at: datetime
    finished_at: datetime | None
    discovered: int
    updated: int
    errors: dict[str, str]
    progress: dict[str, Any] | None = None


class Stats(BaseModel):
    active_jobs: int
    new_this_week: int
    by_country: dict[str, int]
    applications: dict[str, int]
    last_crawl: CrawlRunOut | None


__all__ = ["StatusTransition"]
