from __future__ import annotations

from datetime import datetime

from jobradar_core.models import (
    Application,
    ApplicationStatus,
    FitScore,
    Job,
    StatusTransition,
    Urgency,
    company_key,
    urgency,
    utcnow,
)
from pydantic import BaseModel, Field


class JobOut(Job):
    fit: FitScore | None = None
    application_id: str | None = None
    application_status: ApplicationStatus | None = None
    urgency: Urgency | None = None  # "Reposted 3x, open 9 weeks": looks hard to fill


def with_urgency(out: JobOut, usual: dict[str, float]) -> JobOut:
    """Set `urgency`, judging how long it's been open against what's usual at that company
    (`usual` from JobRepo.usual_weeks)."""
    out.urgency = urgency(out, utcnow(), usual.get(company_key(out.company), usual.get("")))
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


class Stats(BaseModel):
    active_jobs: int
    new_this_week: int
    by_country: dict[str, int]
    applications: dict[str, int]
    last_crawl: CrawlRunOut | None


__all__ = ["StatusTransition"]
