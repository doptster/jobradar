"""Likely questions and the dossier, written by JobRadar's own LLM (optional: needs a key)."""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException
from jobradar_core.models import utcnow
from jobradar_llm import LLMError
from jobradar_prep import (
    QA,
    Dossier,
    band_for,
    build_dossier,
    generate_questions,
)
from jobradar_storage import DocumentRepo

from ...deps import ConfigDep, LLMDep, SessionDep
from .common import app_job, search_client

router = APIRouter()
log = logging.getLogger(__name__)


@router.post("/questions/{app_id}", response_model=list[QA])
def questions(app_id: str, s: SessionDep, llm: LLMDep) -> list[QA]:
    if llm is None:
        raise HTTPException(503, "add an LLM key to generate questions")
    _, job = app_job(s, app_id)
    resume = DocumentRepo(s).latest("resume") or {}
    try:
        qs = generate_questions(llm, job, band_for(job.level, job.track), resume.get("text", ""))
    except (LLMError, ValueError) as e:
        raise HTTPException(502, f"LLM failed: {e}") from e
    DocumentRepo(s).save(
        "prep_questions", {"items": [q.model_dump() for q in qs]}, job_fingerprint=app_id
    )
    s.commit()
    return qs


@router.get("/questions/{app_id}", response_model=list[QA])
def get_questions(app_id: str, s: SessionDep) -> list[QA]:
    data = DocumentRepo(s).latest("prep_questions", app_id) or {"items": []}
    return [QA.model_validate(x) for x in data["items"]]


@router.post("/dossier/{app_id}", response_model=Dossier)
def dossier(app_id: str, s: SessionDep, cfg: ConfigDep, llm: LLMDep) -> Dossier:
    _, job = app_job(s, app_id)
    client = search_client(cfg)
    if client is None and llm is None:
        raise HTTPException(503, "add an LLM key to build a dossier")
    try:
        d = build_dossier(job, client=client, llm=llm, model=cfg.llm.model or "claude-opus-5-5")
    except Exception as e:
        raise HTTPException(502, f"dossier failed: {e}") from e
    DocumentRepo(s).save(
        "prep_dossier", {**d.model_dump(), "at": utcnow().isoformat()}, job_fingerprint=app_id
    )
    s.commit()
    return d


@router.get("/dossier/{app_id}", response_model=Dossier)
def get_dossier(app_id: str, s: SessionDep) -> Dossier:
    data = DocumentRepo(s).latest("prep_dossier", app_id)
    if data is None:
        raise HTTPException(404, "no dossier yet")
    return Dossier.model_validate(data)
