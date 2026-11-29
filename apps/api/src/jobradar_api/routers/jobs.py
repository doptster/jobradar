from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from jobradar_core.models import Country, Level
from jobradar_storage import ApplicationRepo, FitScoreRepo, JobFilter, JobRepo

from ..deps import ConfigDep, SessionDep, fit_impl
from ..schemas import JobOut, JobPage

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("", response_model=JobPage)
def list_jobs(
    s: SessionDep,
    cfg: ConfigDep,
    q: str | None = None,
    country: Annotated[list[Country] | None, Query()] = None,
    level: Annotated[list[Level] | None, Query()] = None,
    min_salary: float | None = None,
    max_salary: float | None = None,
    include_estimated: bool | None = None,
    include_unknown: bool | None = None,
    min_fit: float | None = None,
    sort: Literal["fit", "recent", "salary"] = "fit",
    limit: int = Query(50, le=200),
    offset: int = 0,
) -> JobPage:
    sp = cfg.search.salary
    items, total = JobRepo(s).search_scored(
        JobFilter(
            q=q,
            countries=country,
            levels=level,
            min_salary=min_salary,
            max_salary=max_salary,
            include_estimated=sp.include_estimated
            if include_estimated is None
            else include_estimated,
            include_unknown=sp.include_unknown if include_unknown is None else include_unknown,
            min_fit=min_fit,
            fit_impl=fit_impl(cfg),
            sort=sort,
            limit=limit,
            offset=offset,
        )
    )
    apps = {a.job_fingerprint: a for a in ApplicationRepo(s).list()}
    out = []
    for it in items:
        a = apps.get(it.job.fingerprint)
        out.append(
            JobOut.model_validate(
                {
                    **it.job.model_dump(),
                    "fit": it.fit,
                    "application_id": a.id if a else None,
                    "application_status": a.status if a else None,
                }
            )
        )
    return JobPage(items=out, total=total)


@router.get("/{fingerprint}", response_model=JobOut)
def get_job(fingerprint: str, s: SessionDep, cfg: ConfigDep) -> JobOut:
    job = JobRepo(s).get(fingerprint)
    if job is None:
        raise HTTPException(404, "job not found")
    impl = fit_impl(cfg)
    fit = FitScoreRepo(s).get(fingerprint, impl) if impl else None
    a = ApplicationRepo(s).for_job(fingerprint)
    return JobOut.model_validate(
        {
            **job.model_dump(),
            "fit": fit,
            "application_id": a.id if a else None,
            "application_status": a.status if a else None,
        }
    )
