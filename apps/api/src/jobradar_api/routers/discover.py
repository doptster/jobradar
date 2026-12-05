"""Find more of what you like: similar companies and titles to add, from the jobs you
saved or applied to."""

from __future__ import annotations

from fastapi import APIRouter
from jobradar_core.models import Job
from jobradar_orchestrator import CrawlPipeline
from jobradar_orchestrator.discover import (
    SimilarCompany,
    TitleSuggestion,
    learned_titles,
    similar_companies,
)
from jobradar_orchestrator.manual import watched_companies
from jobradar_storage import ApplicationRepo, JobRepo
from sqlalchemy.orm import Session

from ..deps import ConfigDep, SessionDep

router = APIRouter(prefix="/discover", tags=["discover"])


def _liked(s: Session, jobs: list[Job]) -> list[Job]:
    by_fp = {j.fingerprint: j for j in jobs}
    fps = {a.job_fingerprint for a in ApplicationRepo(s).list()}
    return [by_fp[fp] for fp in fps if fp in by_fp]


@router.get("/companies", response_model=list[SimilarCompany])
def companies(s: SessionDep, cfg: ConfigDep) -> list[SimilarCompany]:
    jobs = JobRepo(s).all()
    return similar_companies(_liked(s, jobs), jobs, watched_companies(cfg))


@router.get("/titles", response_model=list[TitleSuggestion])
def titles(s: SessionDep, cfg: ConfigDep) -> list[TitleSuggestion]:
    jobs = JobRepo(s).all()
    covered = [
        *cfg.search.titles,
        *cfg.search.skip_titles,  # titles you turned off aren't suggested again
        *CrawlPipeline(cfg, s).titles(),
    ]
    return learned_titles(_liked(s, jobs), covered)
