"""What every practice grade shares (mock answers, design stages, coding attempts): the
grader's verdict cleaned up the same way, whoever graded it."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

MAX_POINTS = 3  # points that worked / are missing, each


class FollowUp(BaseModel):
    question: str
    answer: str


def score_1_to_5(score: object) -> int:
    """The grader's score as 1-5; anything unreadable counts as 1."""
    try:
        n: int = int(score)  # type: ignore[call-overload]
    except (TypeError, ValueError):
        n = 1
    return int(max(1, min(5, n)))


def points(items: list[Any]) -> list[str]:
    """Non-empty points, at most MAX_POINTS."""
    return [str(x) for x in items if str(x).strip()][:MAX_POINTS]


def answered(follow_ups: list[FollowUp] | None, limit: int) -> list[FollowUp]:
    """Follow-ups with both a question and an answer, at most `limit`."""
    return [f for f in follow_ups or [] if f.question.strip() and f.answer.strip()][:limit]
