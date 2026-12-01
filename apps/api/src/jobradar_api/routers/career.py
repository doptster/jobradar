"""Onboarding status and resume-driven title suggestions."""

from __future__ import annotations

from collections import Counter

from fastapi import APIRouter, HTTPException
from jobradar_career_match import DeepCompare, deep_compare
from jobradar_core import registry
from jobradar_core.models import TitleFit
from jobradar_llm import LLMError
from jobradar_storage import DocumentRepo, JobRepo
from jobradar_storage.db import JobRow
from pydantic import BaseModel
from sqlalchemy import select

from ..deps import ConfigDep, LLMDep, SessionDep

router = APIRouter(tags=["career"])


class Onboarding(BaseModel):
    has_resume: bool
    has_preferences: bool


@router.get("/onboarding", response_model=Onboarding)
def onboarding(s: SessionDep) -> Onboarding:
    docs = DocumentRepo(s)
    return Onboarding(
        has_resume=docs.latest("resume") is not None,
        has_preferences=docs.latest("preferences") is not None,
    )


def _vocab() -> dict[str, list[str]] | None:
    try:
        from jobradar_skill_extractor import SKILLS

        return SKILLS
    except ImportError:
        return None


@router.get("/career/titles", response_model=list[TitleFit])
def career_titles(s: SessionDep, cfg: ConfigDep) -> list[TitleFit]:
    """Titles your resume fits, best first, with quoted evidence, gaps and open jobs."""
    resume = DocumentRepo(s).latest("resume")
    if resume is None:
        raise HTTPException(404, "upload a resume first")
    matcher = registry.create("career_matcher", cfg.modules.career_matcher.impl)
    fits: list[TitleFit] = matcher.match(resume, _vocab())
    counts = Counter(s.scalars(select(JobRow.level).where(JobRow.active.is_(True))))
    return [f.model_copy(update={"open_jobs": counts.get(f.level.value, 0)}) for f in fits]


@router.post("/jobs/{fp}/deep-compare", response_model=DeepCompare)
def run_deep_compare(fp: str, s: SessionDep, llm: LLMDep) -> DeepCompare:
    """Claude compares your resume with this job, requirement by requirement (on demand)."""
    if llm is None:
        raise HTTPException(503, "add an LLM key to use deep compare")
    job, resume = JobRepo(s).get(fp), DocumentRepo(s).latest("resume")
    if job is None or resume is None:
        raise HTTPException(404, "job or resume not found")
    try:
        dc = deep_compare(
            llm, resume.get("text", ""), f"{job.title} at {job.company}\n\n{job.description}"
        )
    except (LLMError, ValueError) as e:
        raise HTTPException(502, f"LLM failed: {e}") from e
    DocumentRepo(s).save("deep_compare", dc.model_dump(), job_fingerprint=fp)
    s.commit()
    return dc


@router.get("/jobs/{fp}/deep-compare", response_model=DeepCompare)
def get_deep_compare(fp: str, s: SessionDep) -> DeepCompare:
    data = DocumentRepo(s).latest("deep_compare", fp)
    if data is None:
        raise HTTPException(404, "not compared yet")
    return DeepCompare.model_validate(data)
