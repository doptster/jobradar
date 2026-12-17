"""Mock interview: 5 questions, graded by JobRadar's LLM or by Claude Desktop."""

from __future__ import annotations

import logging
from typing import Literal

from fastapi import APIRouter, HTTPException
from jobradar_llm import LLMError
from jobradar_prep import (
    Grade,
    MockSession,
    grade_answer,
    make_grade,
    mock_rules,
    new_session,
)
from jobradar_resume import find_new_claims
from jobradar_storage import DocumentRepo, FitScoreRepo
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ...deps import ConfigDep, LLMDep, SessionDep, fit_impl
from ..documents import _skill_vocab
from .common import MOCK, ScoredIn, app_job

router = APIRouter()
log = logging.getLogger(__name__)


# ---- mock interview ------------------------------------------------------------------------


def _mock(s: Session, app_id: str) -> MockSession | None:
    d = DocumentRepo(s).latest(MOCK, app_id)
    return MockSession.model_validate(d) if d else None


@router.get("/mock/{app_id}", response_model=MockSession)
def get_mock(app_id: str, s: SessionDep) -> MockSession:
    m = _mock(s, app_id)
    if m is None:
        raise HTTPException(404, "no mock interview yet")
    return m


class Rubric(BaseModel):
    """How mock answers are graded, for a grader outside JobRadar (Claude Desktop via MCP)."""

    rubric: dict[str, str]
    scale: str
    weak_score: int
    stronger_answer: str
    follow_ups: int  # follow-ups to ask per question before grading
    probes: dict[str, list[str]]  # example follow-ups by question category


@router.get("/rubric", response_model=Rubric)
def mock_rubric() -> Rubric:
    r = mock_rules()
    return Rubric(
        follow_ups=int(r["follow_ups"]["max"]),
        probes={str(k): [str(x) for x in v] for k, v in r["follow_ups"]["probes"].items()},
        rubric={str(k): str(v) for k, v in r["rubric"].items()},
        scale="1-5 overall; 3 = acceptable for the role's level, 5 = would clearly pass.",
        weak_score=int(r["weak_score"]),
        stronger_answer=(
            "At most 180 words, using only facts from the candidate's resume and their answer. "
            "Never invent numbers, employers, systems, people or outcomes; where a detail is "
            "missing write [add: what kind of detail]. A rewrite that adds facts is dropped."
        ),
    )


@router.post("/mock/{app_id}", response_model=MockSession, status_code=201)
def start_mock(
    app_id: str,
    s: SessionDep,
    cfg: ConfigDep,
    llm: LLMDep,
    grader: Literal["llm", "claude"] = "llm",
    focus: Literal["mixed", "resume"] = "mixed",
) -> MockSession:
    """A new 5-question mock interview for this application. `grader=claude`: Claude Desktop
    grades the answers (through the MCP server, on your Claude plan), so no LLM key is needed;
    otherwise grading needs one. `focus=resume`: every question digs into a line of your
    resume."""
    if llm is None and grader == "llm":
        raise HTTPException(503, "add an LLM key (ANTHROPIC_API_KEY in .env) to grade answers")
    _, job = app_job(s, app_id)
    impl = fit_impl(cfg)
    fit = FitScoreRepo(s).get(job.fingerprint, impl) if impl else None
    resume = (DocumentRepo(s).latest("resume") or {}).get("text", "")
    m = new_session(
        app_id, job, fit.role if fit else None, fit.gaps if fit else None, resume, focus
    )
    DocumentRepo(s).save(MOCK, m.model_dump(mode="json"), job_fingerprint=app_id, impl=m.impl)
    s.commit()
    return m


class AnswerIn(BaseModel):
    index: int
    answer: str


@router.post("/mock/{app_id}/answer", response_model=Grade)
def answer_mock(app_id: str, body: AnswerIn, s: SessionDep, llm: LLMDep) -> Grade:
    if llm is None:
        raise HTTPException(503, "add an LLM key (ANTHROPIC_API_KEY in .env) to grade answers")
    m = _mock(s, app_id)
    if m is None or not 0 <= body.index < len(m.questions):
        raise HTTPException(404, "no such question")
    if not body.answer.strip():
        raise HTTPException(422, "write an answer first")
    _, job = app_job(s, app_id)
    resume = (DocumentRepo(s).latest("resume") or {}).get("text", "")
    try:
        g = grade_answer(
            llm, job, m.questions[body.index], body.answer, resume, find_new_claims, _skill_vocab()
        )
    except (LLMError, ValueError) as e:
        raise HTTPException(502, f"LLM failed: {e}") from e
    m.grades[body.index] = g
    DocumentRepo(s).save(MOCK, m.model_dump(mode="json"), job_fingerprint=app_id, impl=m.impl)
    s.commit()
    return g


class GradeIn(ScoredIn):
    answer: str
    stronger: str | None = None


@router.post("/mock/{app_id}/grade", response_model=Grade)
def save_mock_grade(app_id: str, body: GradeIn, s: SessionDep) -> Grade:
    """Save Claude Desktop's grade for one answer. The same checks as JobRadar's own grading:
    score kept to 1-5, and a stronger answer that claims facts from neither your resume nor
    your answer is dropped, with a note."""
    m = _mock(s, app_id)
    if m is None or not 0 <= body.index < len(m.questions):
        raise HTTPException(404, "no such question")
    if not body.answer.strip():
        raise HTTPException(422, "the answer is empty")
    resume = (DocumentRepo(s).latest("resume") or {}).get("text", "")
    g = make_grade(
        body.answer,
        body.score,
        body.worked,
        body.missing,
        body.stronger,
        resume,
        find_new_claims,
        _skill_vocab(),
        by="claude",
        follow_ups=body.follow_ups,
    )
    m.grades[body.index] = g
    DocumentRepo(s).save(MOCK, m.model_dump(mode="json"), job_fingerprint=app_id, impl=m.impl)
    s.commit()
    return g
