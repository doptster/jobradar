"""Coding round: two problems (one that fits the job, one general) solved in JavaScript in
the web app, where the tests run in your own browser. Each attempt (code, tests passed,
minutes) is saved here; Claude Desktop then reads it, asks follow-ups (complexity, edge
cases) and saves a grade. Problems and their tests are in coding.yaml.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from functools import cache
from pathlib import Path
from typing import Any, Literal

import yaml
from jobradar_core.models import Job, utcnow
from pydantic import BaseModel, Field

from .mock import FollowUp

VERSION = "0.1.0"
MAX_CODE = 20_000  # characters of code kept per attempt


class CodingTest(BaseModel):
    args: list[Any] | None = None  # function problems
    ctor: list[Any] | None = None  # class problems: constructor arguments...
    ops: list[list[Any]] | None = None  # ...and [method, *args] per call
    expected: Any


class Problem(BaseModel):
    id: str
    title: str
    kind: Literal["function", "class"]
    name: str  # the function or class the user writes
    statement: str
    starter: str
    tests: list[CodingTest]
    hints: list[str] = []


class Attempt(BaseModel):
    code: str
    passed: int
    total: int
    minutes: float | None = None
    at: datetime


class CodingGrade(BaseModel):
    score: int = Field(ge=1, le=5)
    worked: list[str]
    missing: list[str]
    follow_ups: list[FollowUp] = []
    at: datetime


class CodingRound(BaseModel):
    id: str
    application_id: str
    created_at: datetime
    problems: list[Problem]
    minutes: int  # target per problem
    attempts: dict[int, Attempt] = {}  # problem index -> latest attempt
    grades: dict[int, CodingGrade] = {}
    impl: str = f"coding@{VERSION}"


@cache
def rules() -> dict[str, Any]:
    return dict(yaml.safe_load((Path(__file__).parent / "coding.yaml").read_text(encoding="utf-8")))


def problems() -> list[Problem]:
    return [Problem.model_validate(p) for p in rules()["problems"]]


def pick_problems(job: Job, avoid: set[str] | None = None) -> list[Problem]:
    """The themed problem the job matches most (title hits count 3 times), then a general
    one; problems in `avoid` (the last round's) only when nothing else is left."""
    avoid = avoid or set()
    raw: list[dict[str, Any]] = rules()["problems"]

    def hits(p: dict[str, Any]) -> int:
        pat = p.get("pattern")
        if not pat:
            return 0
        return 3 * len(re.findall(pat, job.title, re.I)) + len(
            re.findall(pat, job.description, re.I)
        )

    themed = sorted(
        (p for p in raw if not p.get("general") and hits(p) > 0), key=lambda p: -hits(p)
    )
    fresh = [p for p in themed if p["id"] not in avoid]
    general = sorted((p for p in raw if p.get("general")), key=lambda p: p["id"] in avoid)
    picked = [*fresh[:1], *general]
    picked += [p for p in raw if p not in picked]  # never fewer than 2
    return [Problem.model_validate(p) for p in picked[:2]]


def new_coding_round(application_id: str, job: Job, avoid: set[str] | None = None) -> CodingRound:
    return CodingRound(
        id=uuid.uuid4().hex[:12],
        application_id=application_id,
        created_at=utcnow(),
        problems=pick_problems(job, avoid),
        minutes=int(rules()["minutes"]),
    )


def record_attempt(
    r: CodingRound, index: int, code: str, passed: int, minutes: float | None
) -> Attempt:
    """The latest attempt at a problem. The browser reports the test results; they're kept
    within 0..number of tests."""
    n = len(r.problems[index].tests)
    a = Attempt(
        code=code[:MAX_CODE],
        passed=max(0, min(passed, n)),
        total=n,
        minutes=round(minutes, 1) if minutes is not None and minutes >= 0 else None,
        at=utcnow(),
    )
    r.attempts[index] = a
    return a


def grade_problem(
    r: CodingRound,
    index: int,
    score: object,
    worked: list[Any],
    missing: list[Any],
    follow_ups: list[FollowUp] | None = None,
) -> CodingGrade:
    try:
        n = int(score)  # type: ignore[call-overload]
    except (TypeError, ValueError):
        n = 1
    g = CodingGrade(
        score=max(1, min(5, n)),
        worked=[str(x) for x in worked if str(x).strip()][:3],
        missing=[str(x) for x in missing if str(x).strip()][:3],
        follow_ups=[f for f in follow_ups or [] if f.question.strip() and f.answer.strip()][:3],
        at=utcnow(),
    )
    r.grades[index] = g
    return g


def coding_rubric() -> dict[str, Any]:
    r = rules()
    return {
        "rubric": {str(k): str(v) for k, v in r["rubric"].items()},
        "follow_ups": [str(x) for x in r["follow_ups"]],
        "scale": "1-5; 3 = acceptable for the role's level, 5 = would clearly pass.",
    }
