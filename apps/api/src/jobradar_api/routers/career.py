"""Onboarding status and resume-driven title suggestions."""

from __future__ import annotations

from collections import Counter

from fastapi import APIRouter, HTTPException
from jobradar_core import registry
from jobradar_core.models import TitleFit
from jobradar_storage import DocumentRepo
from jobradar_storage.db import JobRow
from pydantic import BaseModel
from sqlalchemy import select

from ..deps import ConfigDep, SessionDep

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
