"""Per job and company: what to prepare, employee reviews, and what JobRadar knows."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, HTTPException
from jobradar_career_match.rules import load_rules
from jobradar_core.models import company_key, utcnow
from jobradar_orchestrator.companies import VisaSignal, company_view
from jobradar_orchestrator.manual import is_recruiter, watched_companies
from jobradar_prep import (
    About,
    PrepBrief,
    ReviewLink,
    Reviews,
    about_company,
    prep_brief,
    review_links,
    summarise_reviews,
)
from jobradar_storage import ApplicationRepo, DocumentRepo, FitScoreRepo, JobRepo
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ...deps import ConfigDep, SessionDep, fit_impl
from .common import search_client

router = APIRouter()
log = logging.getLogger(__name__)


# ---- per job: what to prepare, and what employees say about the company ----


@router.get("/brief/{fingerprint}", response_model=PrepBrief)
def brief(fingerprint: str, s: SessionDep, cfg: ConfigDep) -> PrepBrief:
    """What to prepare for this job: the loop at its level, the JD's themes, the stories
    your resume doesn't show yet, skills to brush up, and practice items."""
    job = JobRepo(s).get(fingerprint)
    if job is None:
        raise HTTPException(404, "job not found")
    impl = fit_impl(cfg)
    return prep_brief(job, FitScoreRepo(s).get(fingerprint, impl) if impl else None)


class ReviewsOut(BaseModel):
    company: str
    links: list[ReviewLink]
    reviews: Reviews | None  # last summary, if you asked for one
    at: str | None = None
    can_search: bool  # a Claude key is set (web search)


def _company_key(company: str) -> str:
    import hashlib

    return "co" + hashlib.sha1(company.strip().lower().encode()).hexdigest()[:30]


@router.get("/reviews", response_model=ReviewsOut)
def get_reviews(company: str, s: SessionDep, cfg: ConfigDep) -> ReviewsOut:
    data = DocumentRepo(s).latest("company_reviews", _company_key(company))
    return ReviewsOut(
        company=company,
        links=review_links(company),
        reviews=Reviews.model_validate(data["reviews"]) if data else None,
        at=data.get("at") if data else None,
        can_search=search_client(cfg) is not None,
    )


@router.post("/reviews", response_model=ReviewsOut)
def search_reviews(
    company: str, s: SessionDep, cfg: ConfigDep, country: str | None = None
) -> ReviewsOut:
    """Summarise employee reviews with Claude web search (on demand; costs one search run)."""
    client = search_client(cfg)
    if client is None:
        raise HTTPException(503, "add a Claude API key to summarise reviews")
    try:
        r = summarise_reviews(company, client, cfg.llm.model or "claude-opus-5-5", country)
    except Exception as e:
        raise HTTPException(502, f"review search failed: {e}") from e
    at = utcnow().isoformat()
    DocumentRepo(s).save(
        "company_reviews",
        {"reviews": r.model_dump(), "at": at},
        job_fingerprint=_company_key(company),
    )
    s.commit()
    return ReviewsOut(
        company=company, links=review_links(company), reviews=r, at=at, can_search=True
    )


# ---- about the company: what JobRadar knows, plus a web summary on request ----


class Known(BaseModel):
    """What JobRadar can say from the jobs it has stored, with no key."""

    key: str
    open_jobs: int
    closed: int
    countries: list[str]
    domains: list[str]
    hard_to_fill: int
    visa: list[VisaSignal]
    visa_of: int
    watched: bool
    applications: int


class AboutOut(BaseModel):
    company: str
    recruiter: bool  # posted by a recruiter for a client it doesn't name: nothing to look up
    known: Known | None
    about: About | None  # last web summary, if you asked for one
    at: str | None = None
    can_search: bool


def _known(s: Session, cfg: Any, company: str) -> Known | None:
    key = company_key(company)
    jobs = JobRepo(s).all()  # loading every job is the slow part: do it once
    view = company_view(key, jobs, {}, watched_companies(cfg), utcnow())
    if view is None:
        return None
    labels = {k: str(v.get("label", k)) for k, v in load_rules().get("domains", {}).items()}
    fps = set(view.open_jobs)
    mine = {j.fingerprint for j in jobs if company_key(j.company) == key}
    return Known(
        key=key,
        open_jobs=len(fps),
        closed=view.closed,
        countries=view.countries,
        domains=[labels.get(d, d.replace("_", " ")) for d in view.domains],
        hard_to_fill=view.hard_to_fill,
        visa=view.visa,
        visa_of=view.visa_of,
        watched=view.watched,
        applications=sum(1 for a in ApplicationRepo(s).list() if a.job_fingerprint in mine),
    )


def _about_out(s: Session, cfg: Any, company: str, fp: str | None) -> AboutOut:
    job = JobRepo(s).get(fp) if fp else None
    data = DocumentRepo(s).latest("company_about", _company_key(company))
    return AboutOut(
        company=company,
        recruiter=bool(job and is_recruiter(job)),
        known=_known(s, cfg, company),
        about=About.model_validate(data["about"]) if data else None,
        at=data.get("at") if data else None,
        can_search=search_client(cfg) is not None,
    )


@router.get("/about", response_model=AboutOut)
def get_about(company: str, s: SessionDep, cfg: ConfigDep, fp: str | None = None) -> AboutOut:
    """`fp`: the job you're looking at, so recruiter posts can say there's no company to
    look up."""
    return _about_out(s, cfg, company, fp)


@router.post("/about", response_model=AboutOut)
def search_about(
    company: str,
    s: SessionDep,
    cfg: ConfigDep,
    country: str | None = None,
    fp: str | None = None,
) -> AboutOut:
    """Build the company summary with Claude web search (on demand; one search run)."""
    client = search_client(cfg)
    if client is None:
        raise HTTPException(503, "add a Claude API key to look the company up")
    out = _about_out(s, cfg, company, fp)
    if out.recruiter:
        raise HTTPException(422, "this job is posted by a recruiter; the client isn't named")
    try:
        a = about_company(company, client, cfg.llm.model or "claude-opus-5-5", country)
    except Exception as e:
        raise HTTPException(502, f"company search failed: {e}") from e
    at = utcnow().isoformat()
    DocumentRepo(s).save(
        "company_about", {"about": a.model_dump(), "at": at}, job_fingerprint=_company_key(company)
    )
    s.commit()
    return out.model_copy(update={"about": a, "at": at})
