"""Feature encoding shared by estimators. Deterministic and dependency-light."""

from __future__ import annotations

from collections import Counter

import numpy as np
from jobradar_core.models import Job, Level, Track, WorkMode

LEVEL_RANK = {
    lvl: i
    for i, lvl in enumerate(
        [
            Level.JUNIOR,
            Level.MID,
            Level.SENIOR,
            Level.LEAD,
            Level.STAFF,
            Level.PRINCIPAL,
            Level.MANAGER,
            Level.SENIOR_MANAGER,
            Level.HEAD,
            Level.DIRECTOR,
            Level.VP,
            Level.CXO,
        ]
    )
}


def monthly_mid(job: Job) -> float | None:
    """Training target: midpoint of the listed monthly salary."""
    s = job.salary.monthly() if job.salary else None
    if s is None:
        return None
    vals = [v for v in (s.min, s.max) if v]
    return sum(vals) / len(vals) if vals else None


class Featurizer:
    def __init__(self, top_skills: int = 40) -> None:
        self.top_skills = top_skills
        self.skills: list[str] = []
        self.countries: list[str] = []
        self.families: list[str] = []

    def fit(self, jobs: list[Job]) -> Featurizer:
        self.skills = [
            s for s, _ in Counter(s for j in jobs for s in j.skills).most_common(self.top_skills)
        ]
        self.countries = sorted({j.country.value for j in jobs})
        self.families = sorted({j.title_family or "none" for j in jobs})
        return self

    def names(self) -> list[str]:
        return (
            ["level_rank", "level_unknown", "is_mgmt", "remote", "n_skills"]
            + [f"country={c}" for c in self.countries]
            + [f"family={f}" for f in self.families]
            + [f"skill={s}" for s in self.skills]
        )

    def transform(self, jobs: list[Job]) -> np.ndarray:
        rows = []
        for j in jobs:
            rank = LEVEL_RANK.get(j.level)
            row = [
                float(rank if rank is not None else 1),
                float(rank is None),
                float(j.track is Track.MANAGEMENT),
                float(j.work_mode is WorkMode.REMOTE),
                float(len(j.skills)),
            ]
            row += [float(j.country.value == c) for c in self.countries]
            row += [float((j.title_family or "none") == f) for f in self.families]
            have = set(j.skills)
            row += [float(s in have) for s in self.skills]
            rows.append(row)
        return np.asarray(rows, dtype=float)
