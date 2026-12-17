"""Prep plans per interviewing application, the weekly routine, the bank, the overview."""

from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import PlainTextResponse
from jobradar_core.events import StatusChanged, bus
from jobradar_core.models import ApplicationStatus, Level, Track
from jobradar_prep import (
    DEFAULT_ROUTINE,
    Band,
    BankItem,
    MockSession,
    PrepPlan,
    RoutineSlot,
    band_for,
    build_plan,
    load_bank,
    to_ics,
    weak_categories,
    weekly_routine,
)
from jobradar_prep import (
    Session as PrepSession,
)
from jobradar_storage import ApplicationRepo, DocumentRepo, JobRepo
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ...deps import ConfigDep, SessionDep, session_factory
from .common import MOCK, app_job

router = APIRouter()
log = logging.getLogger(__name__)


def create_plan(s: Session, app_id: str, interview: date | None = None) -> PrepPlan:
    _, job = app_job(s, app_id)
    today = date.today()
    interview = interview or today + timedelta(days=14)
    plan = build_plan(
        band_for(job.level, job.track),
        interview,
        today,
        f"{job.title} at {job.company}",
        application_id=app_id,
        focus_skills=job.skills,
    )
    DocumentRepo(s).save(
        "prep_plan", plan.model_dump(mode="json"), job_fingerprint=app_id, impl="prep@0.1.0"
    )
    s.commit()
    return plan


def _on_interviewing(ev: StatusChanged) -> None:
    """Auto-create a 2-week plan the first time an application reaches Interviewing."""
    if ev.to_status is not ApplicationStatus.INTERVIEWING:
        return
    try:
        with session_factory()() as s:
            if DocumentRepo(s).latest("prep_plan", ev.application_id) is None:
                create_plan(s, ev.application_id)
    except Exception:  # never break the tracker over prep
        log.exception("could not create prep plan")


bus.subscribe(StatusChanged, _on_interviewing)


class PlanIn(BaseModel):
    interview_date: date | None = None


@router.post("/plan/{app_id}", response_model=PrepPlan)
def new_plan(app_id: str, body: PlanIn, s: SessionDep) -> PrepPlan:
    return create_plan(s, app_id, body.interview_date)


def _plan(s: Session, app_id: str) -> PrepPlan:
    data = DocumentRepo(s).latest("prep_plan", app_id)
    if data is None:
        raise HTTPException(404, "no plan yet")
    return PrepPlan.model_validate(data)


@router.get("/plan/{app_id}", response_model=PrepPlan)
def get_plan(app_id: str, s: SessionDep) -> PrepPlan:
    return _plan(s, app_id)


@router.get("/plan/{app_id}/ics", response_class=PlainTextResponse)
def plan_ics(app_id: str, s: SessionDep) -> PlainTextResponse:
    plan = _plan(s, app_id)
    return PlainTextResponse(
        to_ics(plan.sessions, f"Prep: {plan.title}"),
        media_type="text/calendar",
        headers={"Content-Disposition": 'attachment; filename="prep.ics"'},
    )


class Progress(BaseModel):
    done: bool
    rating: int | None = None  # 1 hard, 2 ok, 3 easy


def _log_history(s: Session, item_id: str | None, rating: int | None) -> None:
    if not item_id:
        return
    docs = DocumentRepo(s)
    state = docs.latest("prep_state") or {"history": {}}
    state["history"][item_id] = [date.today().isoformat(), rating]
    docs.save("prep_state", state)


@router.post("/plan/{app_id}/sessions/{idx}", response_model=PrepPlan)
def mark(app_id: str, idx: int, body: Progress, s: SessionDep) -> PrepPlan:
    plan = _plan(s, app_id)
    if not 0 <= idx < len(plan.sessions):
        raise HTTPException(404, "no such session")
    sess = plan.sessions[idx]
    sess.done, sess.rating = body.done, body.rating
    if body.done:
        _log_history(s, sess.item_id, body.rating)
    DocumentRepo(s).save("prep_plan", plan.model_dump(mode="json"), job_fingerprint=app_id)
    s.commit()
    return plan


class Routine(BaseModel):
    slots: list[RoutineSlot]
    week_start: date
    sessions: list[PrepSession]
    focus: list[str] = []  # categories your mock-interview answers were weakest in


def _band(cfg: Any) -> Band:
    lvl = cfg.profile.current_level
    targets = cfg.search.levels
    if targets:  # prepare for the most senior level you're targeting
        order = list(Level)
        lvl = max(targets, key=order.index)
    track = (
        Track.MANAGEMENT
        if lvl in {Level.MANAGER, Level.SENIOR_MANAGER, Level.HEAD, Level.DIRECTOR, Level.VP}
        else Track.IC
    )
    return band_for(lvl, track)


@router.get("/routine", response_model=Routine)
def routine(s: SessionDep, cfg: ConfigDep) -> Routine:
    docs = DocumentRepo(s)
    slots = [
        RoutineSlot.model_validate(x) for x in (docs.latest("prep_routine") or {}).get("slots", [])
    ] or DEFAULT_ROUTINE
    hist = {
        k: (date.fromisoformat(v[0]), v[1])
        for k, v in (docs.latest("prep_state") or {}).get("history", {}).items()
    }
    today = date.today()
    week = today - timedelta(days=today.weekday())
    mocks = [MockSession.model_validate(d) for d in docs.latest_each(MOCK)]
    return Routine(
        slots=slots,
        week_start=week,
        sessions=weekly_routine(_band(cfg), week, slots, hist),
        focus=list(weak_categories(mocks)),
    )


@router.put("/routine", response_model=Routine)
def set_routine(body: list[RoutineSlot], s: SessionDep, cfg: ConfigDep) -> Routine:
    DocumentRepo(s).save("prep_routine", {"slots": [x.model_dump() for x in body]})
    s.commit()
    return routine(s, cfg)


class Done(BaseModel):
    item_id: str
    rating: int | None = None


@router.post("/routine/done")
def routine_done(body: Done, s: SessionDep) -> dict[str, str]:
    _log_history(s, body.item_id, body.rating)
    s.commit()
    return {"status": "logged"}


@router.get("/bank", response_model=list[BankItem])
def bank(category: str | None = None, band: str | None = None) -> list[BankItem]:
    return [
        i
        for i in load_bank()
        if (not category or i.category == category) and (not band or band in i.levels)
    ]


class Overview(BaseModel):
    application_id: str
    title: str
    company: str
    status: ApplicationStatus
    has_plan: bool
    interview_date: date | None
    done: int
    total: int


@router.get("/overview", response_model=list[Overview])
def overview(s: SessionDep) -> list[Overview]:
    out = []
    active = {ApplicationStatus.SCREENING, ApplicationStatus.INTERVIEWING, ApplicationStatus.OFFER}
    for a in ApplicationRepo(s).list():
        if a.status not in active:
            continue
        job = JobRepo(s).get(a.job_fingerprint)
        data = DocumentRepo(s).latest("prep_plan", a.id)
        plan = PrepPlan.model_validate(data) if data else None
        out.append(
            Overview(
                application_id=a.id,
                title=job.title if job else "?",
                company=job.company if job else "?",
                status=a.status,
                has_plan=plan is not None,
                interview_date=plan.interview_date if plan else None,
                done=sum(x.done for x in plan.sessions) if plan else 0,
                total=len(plan.sessions) if plan else 0,
            )
        )
    return out
