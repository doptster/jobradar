"""P(employer responds) for a job, implementing `ResponsePredictor`.

heuristic  Cold start. Starts from a base rate and adjusts for fit, posting age and
           channel. Coefficients are deliberately modest, hand-set priors, not
           measured facts, and the UI labels them as such.
learned    Logistic regression on *your* outcomes once you have >= `min_outcomes`
           submitted applications; falls back to the heuristic until then.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime

import numpy as np
from jobradar_core.models import Application, ApplicationStatus, FitScore, Job
from sklearn.linear_model import LogisticRegression

S = ApplicationStatus
SUBMITTED = {S.APPLIED, S.SCREENING, S.INTERVIEWING, S.OFFER, S.ACCEPTED, S.REJECTED, S.GHOSTED}
RESPONDED = {S.SCREENING, S.INTERVIEWING, S.OFFER, S.ACCEPTED}
DIRECT = {"greenhouse", "lever", "ashby"}  # company ATS = application lands with the company


def _age_days(job: Job) -> float:
    ts = job.posted_at or job.first_seen
    ts = ts if ts.tzinfo else ts.replace(tzinfo=UTC)
    return max(0.0, (datetime.now(UTC) - ts).total_seconds() / 86400)


def _features(job: Job, fit: FitScore | None) -> list[float]:
    src = job.sources[0].split(":")[0] if job.sources else ""
    return [
        (fit.score if fit else 50.0) / 100,
        min(_age_days(job), 60) / 60,
        float(src in DIRECT),
        float(job.salary is not None),
    ]


class HeuristicResponsePredictor:
    name = "heuristic"
    version = "0.1.0"
    base_rate = 0.12  # prior response rate for a cold application

    def __init__(self, **_: object) -> None:
        pass

    def fit(self, history: list[tuple[Application, Job, FitScore | None]]) -> None:
        return None

    def predict(self, job: Job, fit: FitScore | None) -> float:
        fit_x, age_x, direct, _ = _features(job, fit)
        logit = math.log(self.base_rate / (1 - self.base_rate))
        logit += 2.0 * (fit_x - 0.5)  # strong fit roughly doubles the odds
        logit -= 1.0 * age_x  # stale postings are often filled or swamped
        logit += 0.3 * direct
        return round(1 / (1 + math.exp(-logit)), 3)


class LearnedResponsePredictor:
    name = "learned"
    version = "0.1.0"

    def __init__(self, min_outcomes: int = 20, **_: object) -> None:
        self.min_outcomes = min_outcomes
        self.model: LogisticRegression | None = None
        self.fallback = HeuristicResponsePredictor()
        self.n = 0

    def fit(self, history: list[tuple[Application, Job, FitScore | None]]) -> None:
        rows = []
        for app, job, fit in history:
            reached = {t.to_status for t in app.history} | {app.status}
            if reached & SUBMITTED and app.status not in {S.APPLIED}:  # outcome known
                rows.append((_features(job, fit), int(bool(reached & RESPONDED))))
        self.n = len(rows)
        labels = {y for _, y in rows}
        if self.n < self.min_outcomes or len(labels) < 2:
            self.model = None
            return
        x = np.asarray([f for f, _ in rows])
        y = np.asarray([lab for _, lab in rows])
        self.model = LogisticRegression(C=1.0).fit(x, y)

    def predict(self, job: Job, fit: FitScore | None) -> float:
        if self.model is None:
            return self.fallback.predict(job, fit)
        p = self.model.predict_proba(np.asarray([_features(job, fit)]))[0][1]
        return round(float(p), 3)
