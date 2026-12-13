"""System design round: a ~45-minute design interview set in the job's own business.

The task comes from the job (design.yaml: the task whose pattern the title and description
match most), so a payments job designs a wallet and a growth job an experimentation platform.
The round runs in stages (requirements, rough numbers, API, data model, architecture, a deep
dive, failures; plus delivery for lead roles). Claude Desktop asks each stage, digs in with up
to 2 follow-ups, grades it, and saves it here. JobRadar keeps the time you took per stage:
from when the previous stage was saved to when this one is.

Grading needs no resume check: what a strong answer covers is design knowledge, kept in
design.yaml, not claims about your experience.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from functools import cache
from pathlib import Path
from typing import Any

import yaml
from jobradar_core.models import Job, Level, utcnow
from pydantic import BaseModel, Field

from .mock import FollowUp

VERSION = "0.1.0"
LEAD_LEVELS = {
    Level.LEAD,
    Level.STAFF,
    Level.PRINCIPAL,
    Level.MANAGER,
    Level.SENIOR_MANAGER,
    Level.HEAD,
    Level.DIRECTOR,
    Level.VP,
}


class DesignStage(BaseModel):
    key: str
    name: str
    minutes: int
    ask: str
    covers: list[str]  # what a strong answer covers (show it after grading, not before)


class StageGrade(BaseModel):
    answer: str
    score: int = Field(ge=1, le=5)
    worked: list[str]
    missing: list[str]
    follow_ups: list[FollowUp] = []
    at: datetime
    minutes: float | None = None  # time taken: since the previous stage (or the start) was saved


class DesignRound(BaseModel):
    id: str
    application_id: str
    created_at: datetime
    task_id: str
    title: str
    prompt: str
    stages: list[DesignStage]
    outline: list[str]  # the components of a strong design, for the final scorecard
    grades: dict[int, StageGrade] = {}
    impl: str = f"design@{VERSION}"

    @property
    def done(self) -> bool:
        return len(self.grades) == len(self.stages)


class StageResult(BaseModel):
    name: str
    score: int | None
    minutes: float | None
    target: int


class DesignSummary(BaseModel):
    title: str
    graded: int
    of: int
    average: float | None
    stages: list[StageResult]
    weakest: list[str]  # stage names scoring <= 2, lowest first
    over_time: list[str]  # stages that took more than 1.5x their target


@cache
def rules() -> dict[str, Any]:
    return dict(yaml.safe_load((Path(__file__).parent / "design.yaml").read_text(encoding="utf-8")))


def task_ids() -> list[str]:
    r = rules()
    return [t["id"] for t in r["tasks"]] + [r["default"]["id"]]


def pick_task(job: Job, task_id: str | None = None) -> dict[str, Any]:
    """The task with this id, or the one the job's title and description match most (title
    hits count 3 times); the default when nothing matches."""
    r = rules()
    tasks: list[dict[str, Any]] = [*r["tasks"], r["default"]]
    if task_id:
        for t in tasks:
            if t["id"] == task_id:
                return t
        raise KeyError(task_id)
    best, hits = r["default"], 0
    for t in r["tasks"]:
        n = 3 * len(re.findall(t["pattern"], job.title, re.I)) + len(
            re.findall(t["pattern"], job.description, re.I)
        )
        if n > hits:
            best, hits = t, n
    return dict(best)


def new_round(application_id: str, job: Job, task_id: str | None = None) -> DesignRound:
    r = rules()
    t = pick_task(job, task_id)
    company = job.company or "the company"
    stages = []
    for s in r["stages"]:
        if s.get("lead_only") and job.level not in LEAD_LEVELS:
            continue
        covers = list(t.get("covers", {}).get(s["key"]) or s.get("covers") or [])
        stages.append(
            DesignStage(
                key=s["key"],
                name=s["name"],
                minutes=int(s["minutes"]),
                ask=s["ask"].format(deep_dive=t["deep_dive"]),
                covers=covers,
            )
        )
    return DesignRound(
        id=uuid.uuid4().hex[:12],
        application_id=application_id,
        created_at=utcnow(),
        task_id=t["id"],
        title=t["title"],
        prompt=t["prompt"].format(company=company),
        stages=stages,
        outline=list(t["outline"]),
    )


def grade_stage(
    d: DesignRound,
    index: int,
    answer: str,
    score: object,
    worked: list[Any],
    missing: list[Any],
    follow_ups: list[FollowUp] | None = None,
) -> StageGrade:
    """Record a stage's grade (score kept to 1-5, at most 3 points each, at most 2
    follow-ups) with the minutes since the previous save."""
    now = utcnow()
    since = max([d.created_at, *(g.at for i, g in d.grades.items() if i != index)])
    try:
        n = int(score)  # type: ignore[call-overload]
    except (TypeError, ValueError):
        n = 1
    g = StageGrade(
        answer=answer,
        score=max(1, min(5, n)),
        worked=[str(x) for x in worked if str(x).strip()][:3],
        missing=[str(x) for x in missing if str(x).strip()][:3],
        follow_ups=[f for f in follow_ups or [] if f.question.strip() and f.answer.strip()][:2],
        at=now,
        minutes=round((now - since).total_seconds() / 60, 1),
    )
    d.grades[index] = g
    return g


def summarise(d: DesignRound) -> DesignSummary:
    rows = [
        StageResult(
            name=s.name,
            score=d.grades[i].score if i in d.grades else None,
            minutes=d.grades[i].minutes if i in d.grades else None,
            target=s.minutes,
        )
        for i, s in enumerate(d.stages)
    ]
    scored = [r for r in rows if r.score is not None]
    weak = sorted((r for r in scored if (r.score or 0) <= 2), key=lambda r: r.score or 0)
    return DesignSummary(
        title=d.title,
        graded=len(scored),
        of=len(rows),
        average=round(sum(r.score or 0 for r in scored) / len(scored), 1) if scored else None,
        stages=rows,
        weakest=[r.name for r in weak],
        # a stage that took hours was a break, not slowness
        over_time=[
            r.name for r in rows if r.minutes is not None and 1.5 * r.target < r.minutes <= 120
        ],
    )


def rubric() -> dict[str, str]:
    return {str(k): str(v) for k, v in rules()["rubric"].items()}
