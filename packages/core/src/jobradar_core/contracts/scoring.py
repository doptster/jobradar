from __future__ import annotations

from typing import Protocol, runtime_checkable

from ..config import SearchPrefs
from ..models import Application, FitScore, Job, Profile, SalaryRange


@runtime_checkable
class SalaryEstimator(Protocol):
    """Estimate a monthly salary range for jobs that don't list one."""

    name: str
    version: str

    def fit(self, labelled: list[Job]) -> None: ...

    def estimate(self, job: Job, currency: str) -> SalaryRange | None: ...


@runtime_checkable
class FitScorer(Protocol):
    name: str
    version: str

    def score(self, profile: Profile, prefs: SearchPrefs, job: Job) -> FitScore: ...


@runtime_checkable
class ResponsePredictor(Protocol):
    """P(recruiter responds) for an application, learned from the user's history."""

    name: str
    version: str

    def fit(self, history: list[tuple[Application, Job, FitScore | None]]) -> None: ...

    def predict(self, job: Job, fit: FitScore | None) -> float: ...
