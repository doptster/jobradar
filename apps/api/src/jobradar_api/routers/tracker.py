from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from jobradar_core.models import Application, Contact, LogEntry, utcnow
from jobradar_orchestrator.applied_with import SUBMITTED, record_applied_with
from jobradar_storage import ApplicationRepo, FitScoreRepo, JobRepo
from jobradar_tracker import COLUMNS, InvalidTransition, Reminder, allowed, reminders, transition
from pydantic import BaseModel

from ..deps import ConfigDep, SessionDep, fit_impl
from ..schemas import (
    ApplicationCreate,
    ApplicationOut,
    Board,
    BoardColumn,
    JobSummary,
    NotesIn,
    TransitionIn,
)

router = APIRouter(tags=["tracker"])


def _out(a: Application, s: SessionDep, impl: str | None) -> ApplicationOut:
    job = JobRepo(s).get(a.job_fingerprint)
    fit = FitScoreRepo(s).get(a.job_fingerprint, impl) if impl and job else None
    summary = (
        JobSummary(
            fingerprint=job.fingerprint,
            title=job.title,
            company=job.company,
            country=job.country.value,
            city=job.city,
            url=job.url,
            fit=fit.score if fit else None,
        )
        if job
        else None
    )
    return ApplicationOut.model_validate(
        {**a.model_dump(), "job": summary, "allowed": allowed(a.status)}
    )


@router.get("/applications", response_model=list[ApplicationOut])
def list_applications(s: SessionDep, cfg: ConfigDep) -> list[ApplicationOut]:
    impl = fit_impl(cfg)
    return [_out(a, s, impl) for a in ApplicationRepo(s).list()]


@router.post("/applications", response_model=ApplicationOut, status_code=201)
def create_application(body: ApplicationCreate, s: SessionDep, cfg: ConfigDep) -> ApplicationOut:
    if JobRepo(s).get(body.job_fingerprint) is None:
        raise HTTPException(404, "job not found")
    repo = ApplicationRepo(s)
    if repo.for_job(body.job_fingerprint):
        raise HTTPException(409, "already tracked")
    a = repo.create(body.job_fingerprint, body.status)
    if a.status in SUBMITTED:
        record_applied_with(s, a.id, a.job_fingerprint)
    s.commit()
    return _out(a, s, fit_impl(cfg))


@router.post("/applications/{app_id}/transition", response_model=ApplicationOut)
def move(app_id: str, body: TransitionIn, s: SessionDep, cfg: ConfigDep) -> ApplicationOut:
    repo = ApplicationRepo(s)
    a = repo.get(app_id)
    if a is None:
        raise HTTPException(404, "application not found")
    try:
        updated, t = transition(a, body.to, body.note)
    except InvalidTransition as e:
        raise HTTPException(409, str(e)) from e
    repo.save_transition(app_id, t)
    if t.to_status in SUBMITTED:
        record_applied_with(s, app_id, a.job_fingerprint)
    s.commit()
    return _out(updated, s, fit_impl(cfg))


@router.patch("/applications/{app_id}", response_model=ApplicationOut)
def set_notes(app_id: str, body: NotesIn, s: SessionDep, cfg: ConfigDep) -> ApplicationOut:
    repo = ApplicationRepo(s)
    try:
        repo.set_notes(app_id, body.notes)
    except KeyError as e:
        raise HTTPException(404, "application not found") from e
    s.commit()
    a = repo.get(app_id)
    assert a is not None
    return _out(a, s, fit_impl(cfg))


@router.get("/tracker/board", response_model=Board)
def board(s: SessionDep, cfg: ConfigDep) -> Board:
    impl = fit_impl(cfg)
    apps = [_out(a, s, impl) for a in ApplicationRepo(s).list()]
    return Board(
        columns=[
            BoardColumn(
                status=st,
                items=sorted(
                    [a for a in apps if a.status == st],
                    key=lambda a: a.history[-1].at if a.history else a.created_at,
                    reverse=True,
                ),
            )
            for st in COLUMNS
        ]
    )


# ---- contacts, a timeline log, follow-up dates and reminders ----


class DetailsIn(BaseModel):
    contacts: list[Contact] | None = None
    follow_up_on: date | None = None
    clear_follow_up: bool = False


@router.patch("/applications/{app_id}/details", response_model=ApplicationOut)
def set_details(app_id: str, body: DetailsIn, s: SessionDep, cfg: ConfigDep) -> ApplicationOut:
    repo = ApplicationRepo(s)
    try:
        repo.set_details(app_id, body.contacts, body.follow_up_on, body.clear_follow_up)
    except KeyError as e:
        raise HTTPException(404, "application not found") from e
    s.commit()
    a = repo.get(app_id)
    assert a is not None
    return _out(a, s, fit_impl(cfg))


class LogIn(BaseModel):
    kind: Literal["call", "email", "interview", "note"] = "note"
    text: str
    on: date | None = None


@router.post("/applications/{app_id}/log", response_model=ApplicationOut, status_code=201)
def add_log(app_id: str, body: LogIn, s: SessionDep, cfg: ConfigDep) -> ApplicationOut:
    repo = ApplicationRepo(s)
    entry = LogEntry(kind=body.kind, text=body.text[:5000], on=body.on, at=utcnow())
    try:
        repo.add_log(app_id, entry)
    except KeyError as e:
        raise HTTPException(404, "application not found") from e
    s.commit()
    a = repo.get(app_id)
    assert a is not None
    return _out(a, s, fit_impl(cfg))


class LogEditIn(LogIn):
    at: datetime  # when the entry was logged, as you saw it (guards against editing the wrong one)


def _edit_log(app_id: str, index: int, at: datetime, entry: LogEntry | None, s: Any) -> None:
    try:
        ApplicationRepo(s).edit_log(app_id, index, at, entry)
    except KeyError as e:
        raise HTTPException(404, "application not found") from e
    except IndexError as e:
        raise HTTPException(404, "no such timeline entry") from e
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    s.commit()


@router.put("/applications/{app_id}/log/{index}", response_model=ApplicationOut)
def edit_log(
    app_id: str, index: int, body: LogEditIn, s: SessionDep, cfg: ConfigDep
) -> ApplicationOut:
    """Change an entry you logged. It keeps its place in the timeline (when you logged it)."""
    entry = LogEntry(
        kind=body.kind, text=body.text[:5000], on=body.on, at=body.at, edited_at=utcnow()
    )
    _edit_log(app_id, index, body.at, entry, s)
    a = ApplicationRepo(s).get(app_id)
    assert a is not None
    return _out(a, s, fit_impl(cfg))


@router.delete("/applications/{app_id}/log/{index}", response_model=ApplicationOut)
def delete_log(
    app_id: str, index: int, at: datetime, s: SessionDep, cfg: ConfigDep
) -> ApplicationOut:
    _edit_log(app_id, index, at, None, s)
    a = ApplicationRepo(s).get(app_id)
    assert a is not None
    return _out(a, s, fit_impl(cfg))


@router.get("/applications/{app_id}", response_model=ApplicationOut)
def get_application(app_id: str, s: SessionDep, cfg: ConfigDep) -> ApplicationOut:
    a = ApplicationRepo(s).get(app_id)
    if a is None:
        raise HTTPException(404, "application not found")
    return _out(a, s, fit_impl(cfg))


@router.get("/tracker/reminders", response_model=list[Reminder])
def tracker_reminders(s: SessionDep, cfg: ConfigDep, today: date | None = None) -> list[Reminder]:
    """Follow-ups due, interviews today/tomorrow, no replies, and likely ghosting."""
    apps = ApplicationRepo(s).list()
    jobs = JobRepo(s).get_many([a.job_fingerprint for a in apps])
    companies = {a.id: jobs[a.job_fingerprint].company for a in apps if a.job_fingerprint in jobs}
    t = cfg.tracker
    return reminders(apps, companies, today or utcnow().date(), t.follow_up_days, t.ghost_days)
