"""System design round, asked and graded in Claude Desktop."""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException
from jobradar_prep import (
    DesignRound,
    DesignSummary,
    design_rubric,
    grade_stage,
    new_round,
    summarise,
    task_ids,
)
from jobradar_storage import DocumentRepo
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ...deps import SessionDep
from .common import ScoredIn, app_job

router = APIRouter()
log = logging.getLogger(__name__)


# ---- system design round (asked and graded in Claude Desktop) ------------------------------
DESIGN = "design_round"


def _design(s: Session, app_id: str) -> DesignRound | None:
    d = DocumentRepo(s).latest(DESIGN, app_id)
    return DesignRound.model_validate(d) if d else None


class DesignOut(BaseModel):
    round: DesignRound
    summary: DesignSummary
    rubric: dict[str, str]
    tasks: list[str]  # task ids you can ask for instead


def _design_out(d: DesignRound) -> DesignOut:
    return DesignOut(round=d, summary=summarise(d), rubric=design_rubric(), tasks=task_ids())


@router.get("/design/{app_id}", response_model=DesignOut)
def get_design(app_id: str, s: SessionDep) -> DesignOut:
    d = _design(s, app_id)
    if d is None:
        raise HTTPException(404, "no system design round yet")
    return _design_out(d)


@router.post("/design/{app_id}", response_model=DesignOut, status_code=201)
def start_design(app_id: str, s: SessionDep, task: str | None = None) -> DesignOut:
    """A new system design round for this application, set in the job's business (or the
    task you name). Needs no LLM key: Claude Desktop asks and grades it."""
    _, job = app_job(s, app_id)
    try:
        d = new_round(app_id, job, task)
    except KeyError as e:
        raise HTTPException(422, f"unknown task; pick one of {', '.join(task_ids())}") from e
    DocumentRepo(s).save(DESIGN, d.model_dump(mode="json"), job_fingerprint=app_id, impl=d.impl)
    s.commit()
    return _design_out(d)


class StageIn(ScoredIn):
    answer: str


@router.post("/design/{app_id}/grade", response_model=DesignOut)
def grade_design_stage(app_id: str, body: StageIn, s: SessionDep) -> DesignOut:
    d = _design(s, app_id)
    if d is None or not 0 <= body.index < len(d.stages):
        raise HTTPException(404, "no such stage")
    if not body.answer.strip():
        raise HTTPException(422, "the answer is empty")
    grade_stage(d, body.index, body.answer, body.score, body.worked, body.missing, body.follow_ups)
    DocumentRepo(s).save(DESIGN, d.model_dump(mode="json"), job_fingerprint=app_id, impl=d.impl)
    s.commit()
    return _design_out(d)
