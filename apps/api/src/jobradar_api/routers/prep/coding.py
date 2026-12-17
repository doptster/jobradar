"""Coding round: solved in the web app (tests run in the browser), graded in Claude."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, HTTPException
from jobradar_prep import (
    CodingRound,
    coding_rubric,
    grade_problem,
    new_coding_round,
    record_attempt,
)
from jobradar_storage import DocumentRepo
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ...deps import SessionDep
from .common import ScoredIn, app_job

router = APIRouter()
log = logging.getLogger(__name__)


# ---- coding round: solved in the web app (tests run in the browser), graded in Claude --------
CODING = "coding_round"


def _coding(s: Session, app_id: str) -> CodingRound | None:
    d = DocumentRepo(s).latest(CODING, app_id)
    return CodingRound.model_validate(d) if d else None


def _save_coding(s: Session, r: CodingRound) -> CodingRound:
    DocumentRepo(s).save(
        CODING, r.model_dump(mode="json"), job_fingerprint=r.application_id, impl=r.impl
    )
    s.commit()
    return r


@router.get("/coding/rubric")
def get_coding_rubric() -> dict[str, Any]:
    return coding_rubric()


@router.get("/coding/{app_id}", response_model=CodingRound)
def get_coding(app_id: str, s: SessionDep) -> CodingRound:
    r = _coding(s, app_id)
    if r is None:
        raise HTTPException(404, "no coding round yet")
    return r


@router.post("/coding/{app_id}", response_model=CodingRound, status_code=201)
def start_coding(app_id: str, s: SessionDep) -> CodingRound:
    """Two problems for this application: one that fits the job, one general; the last
    round's problems are used again only if nothing else is left. No LLM key needed."""
    _, job = app_job(s, app_id)
    last = _coding(s, app_id)
    return _save_coding(
        s, new_coding_round(app_id, job, {p.id for p in last.problems} if last else None)
    )


class AttemptIn(BaseModel):
    index: int
    code: str
    passed: int
    minutes: float | None = None


@router.post("/coding/{app_id}/attempt", response_model=CodingRound)
def save_attempt(app_id: str, body: AttemptIn, s: SessionDep) -> CodingRound:
    """Your code and how many of the problem's tests it passed in your browser."""
    r = _coding(s, app_id)
    if r is None or not 0 <= body.index < len(r.problems):
        raise HTTPException(404, "no such problem")
    if not body.code.strip():
        raise HTTPException(422, "write some code first")
    record_attempt(r, body.index, body.code, body.passed, body.minutes)
    r.grades.pop(body.index, None)  # a new attempt needs a new grade
    return _save_coding(s, r)


class CodingGradeIn(ScoredIn):
    pass


@router.post("/coding/{app_id}/grade", response_model=CodingRound)
def save_coding_grade(app_id: str, body: CodingGradeIn, s: SessionDep) -> CodingRound:
    """Claude Desktop's grade for an attempt, after its follow-ups."""
    r = _coding(s, app_id)
    if r is None or not 0 <= body.index < len(r.problems):
        raise HTTPException(404, "no such problem")
    if body.index not in r.attempts:
        raise HTTPException(409, "there's no attempt to grade yet: solve it in the web app first")
    grade_problem(r, body.index, body.score, body.worked, body.missing, body.follow_ups)
    return _save_coding(s, r)
