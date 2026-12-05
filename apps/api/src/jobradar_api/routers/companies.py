"""Company pages: open jobs, your applications, hiring trend, visa signals, board, and
recruiter posts that may be this company."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from jobradar_core.models import ApplicationStatus, company_key, utcnow
from jobradar_orchestrator.companies import CompanyView, company_view
from jobradar_orchestrator.manual import BoardHit, find_board, watched_companies
from jobradar_storage import ApplicationRepo, FitScoreRepo, JobRepo
from pydantic import BaseModel

from ..deps import ConfigDep, SessionDep, fit_impl
from ..schemas import JobOut, with_urgency

router = APIRouter(prefix="/companies", tags=["companies"])


class AppRef(BaseModel):
    id: str
    fingerprint: str
    title: str
    status: ApplicationStatus


class CompanyOut(CompanyView):
    jobs: list[JobOut]  # open jobs, best fit first
    applications: list[AppRef]


@router.get("/{key:path}", response_model=CompanyOut)
def get_company(key: str, s: SessionDep, cfg: ConfigDep) -> CompanyOut:
    """`key` is the company key (`company_key(name)`); a display name works too."""
    key = company_key(key)
    jobs = JobRepo(s).all()
    mine = {j.fingerprint: j for j in jobs if company_key(j.company) == key}
    impl = fit_impl(cfg)
    fits = {}
    if impl:
        for fp in mine:
            if (f := FitScoreRepo(s).get(fp, impl)) is not None:
                fits[fp] = f
    view = company_view(key, jobs, fits, watched_companies(cfg), utcnow())
    if view is None:
        raise HTTPException(404, "no jobs from this company")
    apps = [a for a in ApplicationRepo(s).list() if a.job_fingerprint in mine]
    by_job = {a.job_fingerprint: a for a in apps}
    usual = JobRepo(s).usual_weeks(utcnow())
    last_new = JobRepo(s).company_last_new()
    return CompanyOut(
        **view.model_dump(),
        jobs=[
            with_urgency(
                JobOut.model_validate(
                    {
                        **mine[fp].model_dump(),
                        "fit": fits.get(fp),
                        "application_id": by_job[fp].id if fp in by_job else None,
                        "application_status": by_job[fp].status if fp in by_job else None,
                    }
                ),
                usual,
                last_new,
            )
            for fp in view.open_jobs
        ],
        applications=[
            AppRef(
                id=a.id,
                fingerprint=a.job_fingerprint,
                title=mine[a.job_fingerprint].title,
                status=a.status,
            )
            for a in apps
        ],
    )


@router.post("/{key:path}/find-board", response_model=BoardHit | None)
def find_company_board(key: str, s: SessionDep) -> BoardHit | None:
    """Look for the company's own job board (Greenhouse, Lever, Ashby, SmartRecruiters)."""
    name = next(
        (j.company for j in JobRepo(s).all() if company_key(j.company) == company_key(key)), key
    )
    return find_board(name)
