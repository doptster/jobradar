"""Salary data: how much each market has, and salaries you know first-hand (data points).

Data points only train the estimator. Adding or removing one retrains it and re-estimates
every job without a listed salary, in the background, then rescores (pay is part of fit).
"""

from __future__ import annotations

import logging
import threading
import uuid
from typing import Any

from fastapi import APIRouter, BackgroundTasks, HTTPException
from jobradar_core.models import Country, SalaryPeriod, SalaryPoint
from jobradar_orchestrator import CrawlPipeline
from jobradar_storage import DocumentRepo, load_effective_config
from pydantic import BaseModel, Field

from ..deps import ConfigDep, SessionDep, get_config, session_factory

log = logging.getLogger(__name__)
router = APIRouter(prefix="/salary", tags=["salary"])
KIND = CrawlPipeline.SALARY_POINTS


class PointIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    country: Country
    min: float | None = Field(default=None, gt=0)
    max: float | None = Field(default=None, gt=0)
    currency: str = Field(min_length=3, max_length=3)
    period: SalaryPeriod = SalaryPeriod.MONTHLY
    note: str = Field(default="", max_length=500)


def _points(s: SessionDep) -> list[SalaryPoint]:
    doc = DocumentRepo(s).latest(KIND) or {}
    return [SalaryPoint.model_validate(p) for p in doc.get("points", [])]


def _save(s: SessionDep, points: list[SalaryPoint]) -> None:
    DocumentRepo(s).save(KIND, {"points": [p.model_dump(mode="json") for p in points]})
    s.commit()


def _reestimate_once() -> None:
    with session_factory()() as s:
        pipe = CrawlPipeline(load_effective_config(s, get_config()), s)
        n = pipe.reestimate()
        s.commit()
        pipe.score_all()
        s.commit()
    log.info("re-estimated salaries for %d jobs after a data-point change", n)


# Retraining takes seconds; adding several points quickly must not start one run per point
# (that exhausts the connection pool). One run at a time; changes made meanwhile are picked
# up by one more pass.
_running = threading.Lock()
_pending = threading.Event()


def _reestimate() -> None:
    _pending.set()
    while _pending.is_set() and _running.acquire(blocking=False):
        try:
            while _pending.is_set():
                _pending.clear()
                _reestimate_once()
        finally:
            _running.release()


@router.get("/data")
def salary_data(s: SessionDep, cfg: ConfigDep) -> dict[str, Any]:
    """Labelled salaries per market vs what estimates need."""
    return CrawlPipeline(cfg, s).salary_data()


@router.get("/points", response_model=list[SalaryPoint])
def list_points(s: SessionDep) -> list[SalaryPoint]:
    return _points(s)


@router.post("/points", response_model=SalaryPoint, status_code=201)
def add_point(body: PointIn, s: SessionDep, bg: BackgroundTasks) -> SalaryPoint:
    if body.min is None and body.max is None:
        raise HTTPException(422, "give at least a minimum or a maximum")
    lo, hi = body.min, body.max
    if lo is not None and hi is not None and lo > hi:
        lo, hi = hi, lo
    p = SalaryPoint(
        id=uuid.uuid4().hex[:12],
        **body.model_dump(exclude={"min", "max", "currency"}),
        min=lo,
        max=hi,
        currency=body.currency.upper(),
    )
    _save(s, [*_points(s), p])
    bg.add_task(_reestimate)
    return p


@router.delete("/points/{point_id}", status_code=204)
def delete_point(point_id: str, s: SessionDep, bg: BackgroundTasks) -> None:
    points = _points(s)
    keep = [p for p in points if p.id != point_id]
    if len(keep) == len(points):
        raise HTTPException(404, "data point not found")
    _save(s, keep)
    bg.add_task(_reestimate)
