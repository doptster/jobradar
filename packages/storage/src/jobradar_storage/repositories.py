from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from jobradar_core.models import (
    Application,
    ApplicationStatus,
    Country,
    Job,
    Level,
    StatusTransition,
    utcnow,
)
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from .db import ApplicationRow, JobRow, TransitionRow


@dataclass
class JobFilter:
    q: str | None = None
    countries: list[Country] | None = None
    levels: list[Level] | None = None
    min_salary: float | None = None
    max_salary: float | None = None
    include_estimated: bool = True
    include_unknown: bool = True
    active_only: bool = True
    limit: int = 50
    offset: int = 0


def _job_to_row(job: Job, row: JobRow | None = None) -> JobRow:
    eff = job.effective_salary(include_estimated=True)
    eff = eff.monthly() if eff else None
    row = row or JobRow(fingerprint=job.fingerprint)
    row.title, row.company, row.url = job.title, job.company, job.url
    row.country, row.city, row.work_mode = job.country.value, job.city, job.work_mode.value
    row.level, row.track, row.title_family = job.level.value, job.track.value, job.title_family
    row.salary_min = eff.min if eff else None
    row.salary_max = eff.max if eff else None
    row.salary_source = eff.source.value if eff else None
    row.active, row.posted_at = job.active, job.posted_at
    row.first_seen, row.last_seen = job.first_seen, job.last_seen
    row.data = job.model_dump(mode="json", exclude={"fingerprint"})
    return row


class JobRepo:
    def __init__(self, session: Session) -> None:
        self.s = session

    def get(self, fingerprint: str) -> Job | None:
        row = self.s.get(JobRow, fingerprint)
        return Job.model_validate(row.data) if row else None

    def get_many(self, fingerprints: list[str]) -> dict[str, Job]:
        if not fingerprints:
            return {}
        rows = self.s.scalars(select(JobRow).where(JobRow.fingerprint.in_(fingerprints)))
        return {r.fingerprint: Job.model_validate(r.data) for r in rows}

    def upsert(self, job: Job) -> bool:
        """Insert or update. Returns True if the job is new."""
        row = self.s.get(JobRow, job.fingerprint)
        self.s.add(_job_to_row(job, row))
        return row is None

    def mark_inactive_except(self, seen: set[str]) -> int:
        n = 0
        for row in self.s.scalars(select(JobRow).where(JobRow.active.is_(True))):
            if row.fingerprint not in seen:
                row.active = False
                row.data = {**row.data, "active": False}
                n += 1
        return n

    def search(self, f: JobFilter) -> tuple[list[Job], int]:
        stmt = select(JobRow)
        if f.active_only:
            stmt = stmt.where(JobRow.active.is_(True))
        if f.q:
            like = f"%{f.q.lower()}%"
            stmt = stmt.where(
                or_(func.lower(JobRow.title).like(like), func.lower(JobRow.company).like(like))
            )
        if f.countries:
            stmt = stmt.where(JobRow.country.in_([c.value for c in f.countries]))
        if f.levels:
            stmt = stmt.where(JobRow.level.in_([lv.value for lv in f.levels]))
        if f.min_salary is not None or f.max_salary is not None:
            conds: list[Any] = []
            sal: ColumnElement[bool] = JobRow.salary_source.is_not(None)
            if not f.include_estimated:
                sal = JobRow.salary_source == "listed"
            in_range: list[ColumnElement[bool]] = [sal]
            if f.min_salary is not None:  # overlap: job.max >= min
                in_range.append(func.coalesce(JobRow.salary_max, JobRow.salary_min) >= f.min_salary)
            if f.max_salary is not None:
                in_range.append(func.coalesce(JobRow.salary_min, JobRow.salary_max) <= f.max_salary)
            conds.append(and_(*in_range))
            if f.include_unknown:
                unknown: ColumnElement[bool] = JobRow.salary_source.is_(None)
                if not f.include_estimated:
                    unknown = or_(unknown, JobRow.salary_source == "estimated")
                conds.append(unknown)
            stmt = stmt.where(or_(*conds))
        total = self.s.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        rows = self.s.scalars(
            stmt.order_by(JobRow.first_seen.desc()).limit(f.limit).offset(f.offset)
        )
        return [Job.model_validate(r.data) for r in rows], total


def _app_from_row(row: ApplicationRow) -> Application:
    return Application(
        id=row.id,
        job_fingerprint=row.job_fingerprint,
        status=ApplicationStatus(row.status),
        notes=row.notes,
        created_at=row.created_at,
        history=[
            StatusTransition(
                from_status=ApplicationStatus(t.from_status) if t.from_status else None,
                to_status=ApplicationStatus(t.to_status),
                at=t.at,
                note=t.note,
            )
            for t in row.transitions
        ],
    )


class ApplicationRepo:
    def __init__(self, session: Session) -> None:
        self.s = session

    def create(self, job_fingerprint: str, status: ApplicationStatus) -> Application:
        now = utcnow()
        row = ApplicationRow(
            id=str(uuid.uuid4()),
            job_fingerprint=job_fingerprint,
            status=status.value,
            notes="",
            created_at=now,
        )
        row.transitions.append(TransitionRow(from_status=None, to_status=status.value, at=now))
        self.s.add(row)
        self.s.flush()
        return _app_from_row(row)

    def get(self, app_id: str) -> Application | None:
        row = self.s.get(ApplicationRow, app_id)
        return _app_from_row(row) if row else None

    def list(self) -> list[Application]:
        return [_app_from_row(r) for r in self.s.scalars(select(ApplicationRow))]

    def save_transition(self, app_id: str, t: StatusTransition) -> None:
        row = self.s.get(ApplicationRow, app_id)
        if row is None:
            raise KeyError(app_id)
        row.status = t.to_status.value
        row.transitions.append(
            TransitionRow(
                from_status=t.from_status.value if t.from_status else None,
                to_status=t.to_status.value,
                at=t.at,
                note=t.note,
            )
        )
