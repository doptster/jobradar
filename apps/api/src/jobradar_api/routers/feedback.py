""" "Not for me" with a reason: hide a job (and undo), Tuning suggestions from repeated
reasons, and the status of the personal model."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, BackgroundTasks, HTTPException
from jobradar_core.config import UserPreferences, editable_view
from jobradar_orchestrator import CrawlPipeline
from jobradar_orchestrator.feedback import (
    Feedback,
    TuningSuggestion,
    active_feedback,
    apply_change,
    clear_feedback,
    learning_status,
    reason_labels,
    save_feedback,
    tuning_suggestions,
)
from jobradar_storage import FitScoreRepo, JobRepo
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..deps import ConfigDep, SessionDep, fit_impl
from .preferences import save_preferences

router = APIRouter(tags=["feedback"])


class FeedbackIn(BaseModel):
    reason: str
    note: str = ""


class FeedbackOut(BaseModel):
    feedback: Feedback | None
    hidden: str | None  # the job's hidden reason after rescoring


class Learning(BaseModel):
    liked: int
    disliked: int
    needed: int  # more labels before it starts learning
    active: bool


class FeedbackSummary(BaseModel):
    reasons: dict[str, str]  # key -> label, in menu order
    counts: dict[str, int]
    suggestions: list[TuningSuggestion]
    learning: Learning
    on: bool  # learning turned on in Tuning


def _rescore_one(s: Session, cfg: Any, fp: str) -> str | None:
    job = JobRepo(s).get(fp)
    if job is None:
        raise HTTPException(404, "no such job")
    pipe = CrawlPipeline(cfg, s)
    ((_, fs),) = pipe.score_jobs([job])
    FitScoreRepo(s).upsert(fp, fs)
    s.commit()
    return fs.hidden


@router.get("/jobs/{fp}/feedback", response_model=FeedbackOut)
def get_feedback(fp: str, s: SessionDep) -> FeedbackOut:
    return FeedbackOut(feedback=active_feedback(s).get(fp), hidden=None)


@router.post("/jobs/{fp}/feedback", response_model=FeedbackOut)
def not_for_me(fp: str, body: FeedbackIn, s: SessionDep, cfg: ConfigDep) -> FeedbackOut:
    if JobRepo(s).get(fp) is None:
        raise HTTPException(404, "no such job")
    try:
        fb = save_feedback(s, fp, body.reason, body.note)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    s.commit()
    return FeedbackOut(feedback=fb, hidden=_rescore_one(s, cfg, fp))


@router.delete("/jobs/{fp}/feedback", response_model=FeedbackOut)
def undo(fp: str, s: SessionDep, cfg: ConfigDep) -> FeedbackOut:
    clear_feedback(s, fp)
    s.commit()
    return FeedbackOut(feedback=None, hidden=_rescore_one(s, cfg, fp))


def _suggestions(s: Session, cfg: Any) -> list[TuningSuggestion]:
    fb = active_feedback(s)
    jobs = JobRepo(s).get_many(list(fb))
    impl = fit_impl(cfg) or ""
    fits = {fp: f for fp in fb if (f := FitScoreRepo(s).get(fp, impl)) is not None}
    return tuning_suggestions(fb, jobs, fits, cfg)


@router.get("/feedback", response_model=FeedbackSummary)
def summary(s: SessionDep, cfg: ConfigDep) -> FeedbackSummary:
    fb = active_feedback(s)
    counts: dict[str, int] = {}
    for f in fb.values():
        counts[f.reason] = counts.get(f.reason, 0) + 1
    labelled = CrawlPipeline(cfg, s).labelled(fb)
    liked = sum(1 for *_, y in labelled if y == 1)
    return FeedbackSummary(
        reasons=reason_labels(),
        counts=counts,
        suggestions=_suggestions(s, cfg),
        learning=Learning.model_validate(learning_status(liked, len(labelled) - liked)),
        on=cfg.tuning.learn,
    )


class ApplyIn(BaseModel):
    id: str


@router.post("/feedback/suggestions/apply", response_model=FeedbackSummary)
def apply(body: ApplyIn, s: SessionDep, cfg: ConfigDep, bg: BackgroundTasks) -> FeedbackSummary:
    sug = next((x for x in _suggestions(s, cfg) if x.id == body.id), None)
    if sug is None:
        raise HTTPException(404, "no such suggestion (already applied?)")
    prefs = apply_change(editable_view(cfg).model_dump(mode="json", exclude_none=True), sug.change)
    save_preferences(UserPreferences.model_validate(prefs), s, bg)
    from jobradar_storage import load_effective_config

    from ..deps import get_config

    return summary(s, load_effective_config(s, get_config()))
