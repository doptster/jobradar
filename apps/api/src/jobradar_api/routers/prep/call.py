"""Before the recruiter call: questions, salary anchor, notes."""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException
from jobradar_analytics import market_report
from jobradar_core.models import company_key, utcnow
from jobradar_orchestrator.manual import is_recruiter
from jobradar_prep import (
    CallPrep,
    call_prep,
)
from jobradar_storage import DocumentRepo, FitScoreRepo, JobRepo
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ...deps import ConfigDep, SessionDep, fit_impl

router = APIRouter()
log = logging.getLogger(__name__)


# ---- before the recruiter call: questions, salary anchor, notes ----


class NotesIn(BaseModel):
    text: str


def _market_band(s: Session, country: str, level: str) -> tuple[float, float, float] | None:
    key = f"{country} · {level}"
    band = next((b for b in market_report(JobRepo(s).all()).salary_bands if b.key == key), None)
    return (band.p25, band.p50, band.p75) if band else None


@router.get("/call/{fingerprint}", response_model=CallPrep)
def call_prep_route(fingerprint: str, s: SessionDep, cfg: ConfigDep) -> CallPrep:
    """What to ask the recruiter, a salary range to give, and your call notes."""
    job = JobRepo(s).get(fingerprint)
    if job is None:
        raise HTTPException(404, "job not found")
    impl = fit_impl(cfg)
    fit = FitScoreRepo(s).get(fingerprint, impl) if impl else None
    notes = DocumentRepo(s).latest("call_notes", fingerprint) or {}
    return call_prep(
        job,
        fit,
        recruiter=is_recruiter(job),
        needs_visa_for=[c.value for c in cfg.tuning.needs_visa_for],
        floor_mine=cfg.search.salary.floor(job.country.value),
        my_currency=cfg.search.salary.currency,
        market_band=_market_band(s, job.country.value, job.level.value),
        notes=notes.get("text", ""),
        notes_updated=notes.get("at"),
        usual_weeks=_usual_weeks(s, job.company),
    )


def _usual_weeks(s: SessionDep, company: str) -> float | None:
    usual = JobRepo(s).usual_weeks(utcnow())
    return usual.get(company_key(company), usual.get(""))


@router.put("/call/{fingerprint}/notes")
def save_call_notes(fingerprint: str, body: NotesIn, s: SessionDep) -> dict[str, str]:
    if JobRepo(s).get(fingerprint) is None:
        raise HTTPException(404, "job not found")
    at = utcnow().isoformat()
    DocumentRepo(s).save(
        "call_notes", {"text": body.text[:20000], "at": at}, job_fingerprint=fingerprint
    )
    s.commit()
    return {"at": at}
