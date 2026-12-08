from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from jobradar_core.models import (
    Application,
    ApplicationStatus,
    Contact,
    Country,
    FitScore,
    Job,
    Level,
    LogEntry,
    SalaryRange,
    StatusTransition,
    company_key,
    ghost,
    is_urgent,
    usual_open_weeks,
    utcnow,
    weeks_open,
)
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from .db import (
    ApplicationRow,
    CrawlRunRow,
    DocumentRow,
    FitScoreRow,
    JobRow,
    TransitionRow,
)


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
    min_fit: float | None = None
    fit_impl: str | None = None  # which scorer's results to join, e.g. "rule@0.1.0"
    sort: str = "recent"  # recent | fit | salary
    limit: int = 50
    offset: int = 0
    show_hidden: bool = False  # include jobs your tuning hides
    seen_after: datetime | None = None  # only jobs first found after this
    hard_to_fill: bool = False  # reposted 2+ times, or open 6+ weeks
    ghost: str | None = None  # "hide" or "only": jobs that may not be active


@dataclass
class ScoredJob:
    job: Job
    fit: FitScore | None


REPOST_DATE_JUMP = timedelta(days=14)


def _aware(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def _reposted(old: Job, new: Job) -> int:
    """1 if `new` is the same job posted again: a new id on a site that already listed it,
    reopened after it closed, or its posting date moved forward by 2+ weeks."""
    known = set(old.sources)
    sites = {x.split(":", 1)[0] for x in old.sources} - {"manual"}
    new_id = any(x not in known and x.split(":", 1)[0] in sites for x in new.sources)
    reopened = new.active and not old.active
    moved = bool(
        new.posted_at
        and old.posted_at
        and _aware(new.posted_at) - _aware(old.posted_at) >= REPOST_DATE_JUMP
    )
    return int(new_id or reopened or moved)


def _pay_key(s: SalaryRange | None) -> tuple[str, int | None, int | None] | None:
    """A listed salary as you'd read it (in the job's own currency), to spot real changes."""
    if s is None:
        return None
    m = s.monthly()
    if m.local_currency:
        lo, hi, cur = m.local_min, m.local_max, m.local_currency
    else:
        lo, hi, cur = m.min, m.max, m.currency
    return cur, None if lo is None else round(lo), None if hi is None else round(hi)


def _job_to_row(job: Job, row: JobRow | None = None) -> JobRow:
    eff = job.effective_salary(include_estimated=True)
    eff = eff.monthly() if eff else None
    row = row or JobRow(fingerprint=job.fingerprint)
    row.title, row.company, row.url = job.title, job.company, job.url
    row.country, row.city, row.work_mode = job.country.value, job.city, job.work_mode.value
    row.level, row.track, row.title_family = job.level.value, job.track.value, job.title_family
    row.salary_min = eff.min if eff else None
    row.salary_max = eff.max if eff else None
    # "derived": a rough estimate from another market's pay. Shown, but filters treat it as
    # unknown pay, so a guess never hides a job.
    row.salary_source = ("derived" if eff.derived_from else eff.source.value) if eff else None
    row.active, row.posted_at = job.active, job.posted_at
    row.first_seen, row.last_seen = job.first_seen, job.last_seen
    row.reposts = job.reposts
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
        """Insert or update. Returns True if the job is new. Remembers the previous listed
        salary when it changes, and clears `closed_at` when a closed job reappears."""
        row = self.s.get(JobRow, job.fingerprint)
        if row is not None:
            old = Job.model_validate(row.data)
            if _pay_key(old.salary) != _pay_key(job.salary):
                job = job.model_copy(
                    update={"prev_salary": old.salary, "salary_changed_at": utcnow()}
                )
            elif job.salary_changed_at is None:
                job = job.model_copy(
                    update={
                        "prev_salary": old.prev_salary,
                        "salary_changed_at": old.salary_changed_at,
                    }
                )
            job = job.model_copy(update={"reposts": old.reposts + _reposted(old, job)})
            if job.active:
                job = job.model_copy(update={"closed_at": None})
            elif job.closed_at is None:
                job = job.model_copy(update={"closed_at": old.closed_at})
        self.s.add(_job_to_row(job, row))
        return row is None

    def _open_rows(self) -> list[tuple[str, str, datetime, int]]:
        """(fingerprint, company key, open since, reposts) of active jobs, without loading
        each job's full data."""
        rows = self.s.execute(
            select(
                JobRow.fingerprint,
                JobRow.company,
                JobRow.posted_at,
                JobRow.first_seen,
                JobRow.reposts,
            ).where(JobRow.active.is_(True))
        )
        out = []
        for fp, company, posted, first, reposts in rows:
            since = min(_aware(t) for t in (posted, first) if t is not None)
            out.append((fp, company_key(company), since, reposts or 0))
        return out

    def usual_weeks(self, now: datetime) -> dict[str, float]:
        """How long each company's active jobs are usually open (median weeks); "" = market."""
        return usual_open_weeks([(k, since) for _, k, since, _ in self._open_rows()], now)

    def hard_to_fill(self, now: datetime) -> set[str]:
        rows = self._open_rows()
        usual = usual_open_weeks([(k, since) for _, k, since, _ in rows], now)
        return {
            fp
            for fp, k, since, reposts in rows
            if is_urgent(reposts, weeks_open(since, now), usual.get(k, usual[""]))
        }

    def company_last_new(self) -> dict[str, datetime]:
        """When each company (key) last posted a job JobRadar hadn't seen before."""
        out: dict[str, datetime] = {}
        rows = self.s.execute(
            select(JobRow.company, func.max(JobRow.first_seen)).group_by(JobRow.company)
        )
        for company, last in rows:
            k = company_key(company)
            if last is not None and (k not in out or _aware(last) > out[k]):
                out[k] = _aware(last)
        return out

    def ghosts(self, now: datetime) -> set[str]:
        """Active jobs that may not be active any more (see `jobradar_core.models.ghost`)."""
        last = self.company_last_new()
        rows = self.s.scalars(select(JobRow).where(JobRow.active.is_(True)))
        out = set()
        for r in rows:
            j = Job.model_validate(r.data)
            if ghost(j, now, last.get(company_key(j.company))) is not None:
                out.add(r.fingerprint)
        return out

    def all(self, limit: int = 50_000) -> list[Job]:
        """Every stored job, active or not (analytics)."""
        rows = self.s.scalars(select(JobRow).order_by(JobRow.first_seen.desc()).limit(limit))
        return [Job.model_validate(r.data) for r in rows]

    def listed_salaries(self, limit: int = 20_000) -> list[Job]:
        """Jobs (active or not) whose salary was listed: training data for estimators."""
        rows = self.s.scalars(
            select(JobRow)
            .where(JobRow.salary_source == "listed")
            .order_by(JobRow.last_seen.desc())
            .limit(limit)
        )
        return [Job.model_validate(r.data) for r in rows]

    #: Sources a crawl doesn't re-fetch every run: jobs only from these aren't expired for being
    #: unseen, but after KEEP_UNSEEN_DAYS without a sighting.
    NOT_RECRAWLED = ("manual", "email_alerts")
    KEEP_UNSEEN_DAYS = 30

    def mark_inactive_except(self, seen: set[str]) -> int:
        n = 0
        cutoff = utcnow() - timedelta(days=self.KEEP_UNSEEN_DAYS)
        for row in self.s.scalars(select(JobRow).where(JobRow.active.is_(True))):
            sources = row.data.get("sources") or []
            only_not_recrawled = bool(sources) and all(
                str(x).split(":", 1)[0] in self.NOT_RECRAWLED for x in sources
            )
            last = row.last_seen if row.last_seen.tzinfo else row.last_seen.replace(tzinfo=UTC)
            if only_not_recrawled and last >= cutoff:
                continue
            if row.fingerprint not in seen:
                row.active = False
                row.data = {**row.data, "active": False, "closed_at": utcnow().isoformat()}
                n += 1
        return n

    def search(self, f: JobFilter) -> tuple[list[Job], int]:
        items, total = self.search_scored(f)
        return [i.job for i in items], total

    def search_scored(self, f: JobFilter) -> tuple[list[ScoredJob], int]:
        stmt = select(JobRow, FitScoreRow).outerjoin(
            FitScoreRow,
            and_(FitScoreRow.job_fingerprint == JobRow.fingerprint, FitScoreRow.impl == f.fit_impl),
        )
        if f.min_fit is not None:
            stmt = stmt.where(FitScoreRow.score >= f.min_fit)
        if not f.show_hidden:
            stmt = stmt.where(FitScoreRow.hidden.is_(None))
        if f.active_only:
            stmt = stmt.where(JobRow.active.is_(True))
        if f.seen_after is not None:
            stmt = stmt.where(JobRow.first_seen > f.seen_after)
        if f.hard_to_fill:
            stmt = stmt.where(JobRow.fingerprint.in_(self.hard_to_fill(utcnow())))
        if f.ghost in ("hide", "only"):
            ghosts = self.ghosts(utcnow())
            col = JobRow.fingerprint
            stmt = stmt.where(col.not_in(ghosts) if f.ghost == "hide" else col.in_(ghosts))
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
            sal: ColumnElement[bool] = JobRow.salary_source.in_(["listed", "estimated"])
            if not f.include_estimated:
                sal = JobRow.salary_source == "listed"
            in_range: list[ColumnElement[bool]] = [sal]
            if f.min_salary is not None:  # overlap: job.max >= min
                in_range.append(func.coalesce(JobRow.salary_max, JobRow.salary_min) >= f.min_salary)
            if f.max_salary is not None:
                in_range.append(func.coalesce(JobRow.salary_min, JobRow.salary_max) <= f.max_salary)
            conds.append(and_(*in_range))
            if f.include_unknown:
                unknown: ColumnElement[bool] = or_(
                    JobRow.salary_source.is_(None), JobRow.salary_source == "derived"
                )
                if not f.include_estimated:
                    unknown = or_(unknown, JobRow.salary_source == "estimated")
                conds.append(unknown)
            stmt = stmt.where(or_(*conds))
        total = self.s.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        order: list[Any] = {
            "fit": [func.coalesce(FitScoreRow.score, -1).desc()],
            "chance": [func.coalesce(FitScoreRow.chance, -1).desc()],
            "salary": [func.coalesce(JobRow.salary_max, JobRow.salary_min, -1).desc()],
        }.get(f.sort, [])
        order += [func.coalesce(JobRow.posted_at, JobRow.first_seen).desc(), JobRow.fingerprint]
        rows = self.s.execute(stmt.order_by(*order).limit(f.limit).offset(f.offset)).all()
        return [ScoredJob(Job.model_validate(j.data), _fit(fs)) for j, fs in rows], total


def _fit(row: FitScoreRow | None) -> FitScore | None:
    if row is None:
        return None
    return FitScore(
        score=row.score,
        components=row.components,
        reasons=row.reasons,
        impl=row.impl,
        chance=row.chance,
        matched=row.matched or [],
        gaps=row.gaps or [],
        role=row.role,
        specialty=row.specialty,
        hidden=row.hidden,
        work_auth=row.work_auth,
        dealbreakers=row.dealbreakers or [],
    )


class FitScoreRepo:
    def __init__(self, session: Session) -> None:
        self.s = session

    def upsert(self, fingerprint: str, fs: FitScore) -> None:
        row = self.s.get(FitScoreRow, (fingerprint, fs.impl)) or FitScoreRow(
            job_fingerprint=fingerprint, impl=fs.impl
        )
        row.score, row.components, row.reasons = fs.score, fs.components, fs.reasons
        row.chance = fs.chance
        row.matched, row.gaps, row.role = fs.matched, fs.gaps, fs.role
        row.specialty, row.hidden, row.work_auth = fs.specialty, fs.hidden, fs.work_auth
        row.dealbreakers = fs.dealbreakers
        row.computed_at = utcnow()
        self.s.add(row)

    def get(self, fingerprint: str, impl: str) -> FitScore | None:
        return _fit(self.s.get(FitScoreRow, (fingerprint, impl)))

    def hidden_count(self, impl: str) -> int:
        """Active jobs your tuning currently hides."""
        stmt = (
            select(func.count())
            .select_from(FitScoreRow)
            .join(JobRow, JobRow.fingerprint == FitScoreRow.job_fingerprint)
            .where(FitScoreRow.impl == impl, FitScoreRow.hidden.is_not(None), JobRow.active)
        )
        return int(self.s.scalar(stmt) or 0)


class CrawlRunRepo:
    def __init__(self, session: Session) -> None:
        self.s = session

    def latest(self, n: int = 10) -> list[CrawlRunRow]:
        return list(
            self.s.scalars(select(CrawlRunRow).order_by(CrawlRunRow.started_at.desc()).limit(n))
        )

    QUIET = timedelta(minutes=15)  # a running crawl saves a heartbeat at least every minute

    @staticmethod
    def last_heard(r: CrawlRunRow) -> datetime:
        at = (r.progress or {}).get("at")
        try:
            return datetime.fromisoformat(at) if at else r.started_at
        except ValueError:
            return r.started_at

    def close_dead(self) -> int:
        """Finish runs that stopped without saying so (the app restarted mid-crawl, or the
        crawl stopped responding), so they don't look 'running' and block a new crawl."""
        now = utcnow()
        dead = [
            r
            for r in self.s.scalars(select(CrawlRunRow).where(CrawlRunRow.finished_at.is_(None)))
            if now - _aware(self.last_heard(r)) > self.QUIET
        ]
        for r in dead:
            r.finished_at = now
            r.errors = {
                **(r.errors or {}),
                "crawl": "stopped without finishing (the app restarted, or the crawl stopped "
                "responding). Press Crawl now to run it again.",
            }
        if dead:
            self.s.commit()
        return len(dead)


def _app_from_row(row: ApplicationRow) -> Application:
    return Application(
        id=row.id,
        job_fingerprint=row.job_fingerprint,
        status=ApplicationStatus(row.status),
        notes=row.notes,
        created_at=row.created_at,
        contacts=[Contact.model_validate(c) for c in row.contacts or []],
        log=[LogEntry.model_validate(e) for e in row.log or []],
        follow_up_on=row.follow_up_on,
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

    def for_job(self, job_fingerprint: str) -> Application | None:
        row = self.s.scalar(
            select(ApplicationRow).where(ApplicationRow.job_fingerprint == job_fingerprint)
        )
        return _app_from_row(row) if row else None

    def set_details(
        self,
        app_id: str,
        contacts: Sequence[Contact] | None = None,
        follow_up_on: date | None = None,
        clear_follow_up: bool = False,
    ) -> None:
        row = self.s.get(ApplicationRow, app_id)
        if row is None:
            raise KeyError(app_id)
        if contacts is not None:
            row.contacts = [c.model_dump(mode="json") for c in contacts]
        if follow_up_on is not None or clear_follow_up:
            row.follow_up_on = follow_up_on

    def add_log(self, app_id: str, entry: LogEntry) -> None:
        row = self.s.get(ApplicationRow, app_id)
        if row is None:
            raise KeyError(app_id)
        row.log = [*(row.log or []), entry.model_dump(mode="json")]

    def edit_log(self, app_id: str, index: int, at: datetime, entry: LogEntry | None) -> None:
        """Replace (or with `entry=None`, remove) one log entry.

        `at` is when the entry was logged, as you last saw it: if it no longer matches the
        entry at `index` (it was removed or changed meanwhile), nothing is changed.
        """
        row = self.s.get(ApplicationRow, app_id)
        if row is None:
            raise KeyError(app_id)
        log = list(row.log or [])
        if not 0 <= index < len(log):
            raise IndexError(index)
        if LogEntry.model_validate(log[index]).at != at:
            raise ValueError("the timeline changed; reload and try again")
        if entry is None:
            del log[index]
        else:
            log[index] = entry.model_dump(mode="json")
        row.log = log

    def set_notes(self, app_id: str, notes: str) -> None:
        row = self.s.get(ApplicationRow, app_id)
        if row is None:
            raise KeyError(app_id)
        row.notes = notes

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


class DocumentRepo:
    def __init__(self, session: Session) -> None:
        self.s = session

    def save(
        self,
        kind: str,
        data: dict[str, Any],
        job_fingerprint: str | None = None,
        impl: str | None = None,
    ) -> int:
        row = DocumentRow(
            kind=kind, data=data, job_fingerprint=job_fingerprint, impl=impl, created_at=utcnow()
        )
        self.s.add(row)
        self.s.flush()
        return row.id

    def latest(self, kind: str, job_fingerprint: str | None = None) -> dict[str, Any] | None:
        stmt = select(DocumentRow).where(DocumentRow.kind == kind)
        stmt = stmt.where(
            DocumentRow.job_fingerprint == job_fingerprint
            if job_fingerprint is not None
            else DocumentRow.job_fingerprint.is_(None)
        )
        row = self.s.scalar(stmt.order_by(DocumentRow.id.desc()).limit(1))
        return row.data if row else None

    def latest_row(
        self, kind: str, job_fingerprint: str | None = None
    ) -> tuple[int, datetime] | None:
        """(id, created_at) of the latest document, e.g. to name a resume version."""
        stmt = select(DocumentRow).where(DocumentRow.kind == kind)
        stmt = stmt.where(
            DocumentRow.job_fingerprint == job_fingerprint
            if job_fingerprint is not None
            else DocumentRow.job_fingerprint.is_(None)
        )
        row = self.s.scalar(stmt.order_by(DocumentRow.id.desc()).limit(1))
        return (row.id, row.created_at) if row else None

    def latest_each_keyed(self, kind: str) -> dict[str, dict[str, Any]]:
        rows = self.s.scalars(
            select(DocumentRow).where(DocumentRow.kind == kind).order_by(DocumentRow.id.desc())
        )
        out: dict[str, dict[str, Any]] = {}
        for r in rows:
            if r.job_fingerprint is not None:
                out.setdefault(r.job_fingerprint, r.data)
        return out

    def latest_each(self, kind: str) -> list[dict[str, Any]]:
        """The latest document of `kind` for each key (e.g. one mock session per application)."""
        rows = self.s.scalars(
            select(DocumentRow).where(DocumentRow.kind == kind).order_by(DocumentRow.id.desc())
        )
        seen: dict[str | None, dict[str, Any]] = {}
        for r in rows:
            seen.setdefault(r.job_fingerprint, r.data)
        return list(seen.values())


def load_effective_config(session: Session, base: Any) -> Any:
    """config.yaml (`base`) overlaid with preferences saved from the portal."""
    from jobradar_core.config import effective_config

    return effective_config(base, DocumentRepo(session).latest("preferences"))
