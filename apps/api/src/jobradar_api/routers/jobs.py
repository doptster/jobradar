from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from jobradar_core.fx import convert
from jobradar_core.models import Country, Level
from jobradar_storage import ApplicationRepo, FitScoreRepo, JobFilter, JobRepo
from pydantic import BaseModel

from ..deps import ConfigDep, SessionDep, fit_impl
from ..schemas import JobOut, JobPage

router = APIRouter(prefix="/jobs", tags=["jobs"])


class Filters(BaseModel):
    """The Jobs page filters, shared by the list and Apply now."""

    q: str | None = None
    country: list[Country] | None = None
    level: list[Level] | None = None
    min_salary: float | None = None
    salary_currency: str | None = None  # currency of min/max_salary; default: yours
    max_salary: float | None = None
    include_estimated: bool | None = None
    include_unknown: bool | None = None
    min_fit: float | None = None
    show_hidden: bool = False

    def to_filter(self, cfg: ConfigDep, **kw: Any) -> JobFilter:
        sp = cfg.search.salary

        def mine(v: float | None) -> float | None:  # into your currency
            try:
                return convert(v, self.salary_currency or sp.currency, sp.currency)
            except KeyError:
                return v

        return JobFilter(
            q=self.q,
            countries=self.country,
            levels=self.level,
            min_salary=mine(self.min_salary),
            max_salary=mine(self.max_salary),
            include_estimated=sp.include_estimated
            if self.include_estimated is None
            else self.include_estimated,
            include_unknown=sp.include_unknown
            if self.include_unknown is None
            else self.include_unknown,
            min_fit=self.min_fit,
            fit_impl=fit_impl(cfg),
            show_hidden=self.show_hidden,
            **kw,
        )


def _filters(
    q: str | None = None,
    country: Annotated[list[Country] | None, Query()] = None,
    level: Annotated[list[Level] | None, Query()] = None,
    min_salary: float | None = None,
    salary_currency: str | None = None,
    max_salary: float | None = None,
    include_estimated: bool | None = None,
    include_unknown: bool | None = None,
    min_fit: float | None = None,
    show_hidden: bool = False,
) -> Filters:
    return Filters(
        q=q,
        country=country,
        level=level,
        min_salary=min_salary,
        salary_currency=salary_currency,
        max_salary=max_salary,
        include_estimated=include_estimated,
        include_unknown=include_unknown,
        min_fit=min_fit,
        show_hidden=show_hidden,
    )


FiltersDep = Annotated[Filters, Depends(_filters)]


@router.get("", response_model=JobPage)
def list_jobs(
    s: SessionDep,
    cfg: ConfigDep,
    f: FiltersDep,
    sort: Literal["fit", "chance", "recent", "salary"] = "fit",
    limit: int = Query(50, le=200),
    offset: int = 0,
) -> JobPage:
    items, total = JobRepo(s).search_scored(f.to_filter(cfg, sort=sort, limit=limit, offset=offset))
    impl = fit_impl(cfg)
    hidden = FitScoreRepo(s).hidden_count(impl) if impl else 0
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
    return JobPage(items=out, total=total, hidden=hidden)


class TopPick(BaseModel):
    job: JobOut
    why: str


@router.get("/top-picks", response_model=list[TopPick])
def top_picks_route(s: SessionDep, cfg: ConfigDep, f: FiltersDep) -> list[TopPick]:
    """The few jobs worth applying to now (search.top_picks), within the Jobs page filters."""
    from jobradar_analytics import top_picks

    rule = cfg.search.top_picks.min_fit
    f = f.model_copy(update={"min_fit": max(rule, f.min_fit or 0), "show_hidden": False})
    items, _ = JobRepo(s).search_scored(f.to_filter(cfg, sort="fit", limit=500))
    tracked = {a.job_fingerprint for a in ApplicationRepo(s).list()}
    picks = top_picks([(i.job, i.fit) for i in items], cfg.search, tracked)
    by_fp = {i.job.fingerprint: i for i in items}
    return [
        TopPick(
            job=JobOut.model_validate(
                {**by_fp[p.fingerprint].job.model_dump(), "fit": by_fp[p.fingerprint].fit}
            ),
            why=p.why,
        )
        for p in picks
    ]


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
