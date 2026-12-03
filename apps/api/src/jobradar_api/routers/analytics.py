from __future__ import annotations

from fastapi import APIRouter, HTTPException
from jobradar_analytics import (
    Coverage,
    MarketReport,
    PersonalReport,
    ResumeGaps,
    coverage,
    market_report,
    personal_report,
    resume_gaps,
)
from jobradar_core import registry
from jobradar_orchestrator import applied_with_all
from jobradar_storage import ApplicationRepo, FitScoreRepo, JobRepo
from pydantic import BaseModel

from ..deps import ConfigDep, SessionDep, fit_impl

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/market", response_model=MarketReport)
def market(s: SessionDep) -> MarketReport:
    return market_report(JobRepo(s).all())


class CoverageOut(Coverage):
    enabled: list[str]  # sources switched on in your config
    suggestions: list[str]  # what to switch on to see more of the market


@router.get("/coverage", response_model=CoverageOut)
def coverage_route(s: SessionDep, cfg: ConfigDep) -> CoverageOut:
    """Where your jobs come from, and what each source alone would have missed."""
    cov = coverage(JobRepo(s).all())
    on = sorted(cfg.enabled_sources())
    tips: list[str] = []
    if "email_alerts" not in on:
        tips.append(
            "Turn on job-alert email import (Settings → Email) to bring in LinkedIn and "
            "JobStreet alerts; it's the main way to cover what those sites show."
        )
    if "web_search" not in on:
        tips.append("Add a Claude API key and turn on web search to find career-page postings.")
    if cov.by_country.get("MY", 0) < cov.by_country.get("SG", 0) / 3:
        tips.append(
            "Malaysia is thin: add Malaysian company boards in Settings → Companies "
            "(most Malaysian hiring is on SmartRecruiters, e.g. jobs.smartrecruiters.com/Grab)."
        )
    return CoverageOut(**cov.model_dump(), enabled=on, suggestions=tips)


@router.get("/personal", response_model=PersonalReport)
def personal(s: SessionDep) -> PersonalReport:
    apps = ApplicationRepo(s).list()
    jobs = JobRepo(s).get_many([a.job_fingerprint for a in apps])
    return personal_report(apps, jobs, applied_with=applied_with_all(s))


class ResponseChance(BaseModel):
    probability: float
    model: str  # "heuristic" until enough of your own outcomes exist
    trained_on: int


@router.get("/response/{fp}", response_model=ResponseChance)
def response_chance(fp: str, s: SessionDep, cfg: ConfigDep) -> ResponseChance:
    job = JobRepo(s).get(fp)
    if job is None:
        raise HTTPException(404, "job not found")
    impl = fit_impl(cfg)
    fits = FitScoreRepo(s)
    pred = registry.create("response_predictor", cfg.modules.response_predictor.impl)
    apps = ApplicationRepo(s).list()
    jobs = JobRepo(s).get_many([a.job_fingerprint for a in apps])
    history = [
        (a, jobs[a.job_fingerprint], fits.get(a.job_fingerprint, impl) if impl else None)
        for a in apps
        if a.job_fingerprint in jobs
    ]
    pred.fit(history)
    learned = getattr(pred, "model", None) is not None
    return ResponseChance(
        probability=pred.predict(job, fits.get(fp, impl) if impl else None),
        model=f"{pred.name}" if learned or pred.name == "heuristic" else "heuristic (fallback)",
        trained_on=getattr(pred, "n", 0),
    )


@router.get("/resume-gaps", response_model=ResumeGaps)
def resume_gaps_route(s: SessionDep, cfg: ConfigDep) -> ResumeGaps:
    """Across your top matches: what they keep asking for that your resume doesn't show."""
    from jobradar_storage import DocumentRepo, JobFilter

    impl = fit_impl(cfg)
    items, _ = JobRepo(s).search_scored(JobFilter(fit_impl=impl, sort="fit", limit=60))
    resume = DocumentRepo(s).latest("resume") or {}
    return resume_gaps([(i.job, i.fit) for i in items], str(resume.get("text", "")))
