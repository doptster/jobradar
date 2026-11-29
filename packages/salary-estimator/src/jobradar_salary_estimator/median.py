"""MedianSalaryEstimator: group medians by (country, level), falling back to country.

Used directly for small datasets and as the cold-start fallback of the GBM estimator.
"""

from __future__ import annotations

import statistics
from collections import defaultdict

from jobradar_core.models import Confidence, Job, SalaryRange, SalarySource

from .features import monthly_mid


def _quartiles(vals: list[float]) -> tuple[float, float, float]:
    if len(vals) == 1:
        return vals[0], vals[0], vals[0]
    q = statistics.quantiles(vals, n=4, method="inclusive")
    return q[0], q[1], q[2]


class MedianSalaryEstimator:
    name = "median"
    version = "0.1.0"

    def __init__(self, min_group: int = 5, **_: object) -> None:
        self.min_group = min_group
        self.currency: str | None = None
        self.by_level: dict[tuple[str, str], list[float]] = defaultdict(list)
        self.by_country: dict[str, list[float]] = defaultdict(list)

    def fit(self, labelled: list[Job]) -> None:
        self.by_level.clear()
        self.by_country.clear()
        for j in labelled:
            y = monthly_mid(j)
            if y is None or j.salary is None:
                continue
            self.currency = j.salary.currency
            self.by_level[(j.country.value, j.level.value)].append(y)
            self.by_country[j.country.value].append(y)

    def estimate(self, job: Job, currency: str) -> SalaryRange | None:
        if self.currency and currency != self.currency:
            return None
        grp = self.by_level.get((job.country.value, job.level.value), [])
        conf = Confidence.MEDIUM
        if len(grp) < self.min_group:
            grp, conf = self.by_country.get(job.country.value, []), Confidence.LOW
        if len(grp) < self.min_group:
            return None
        p25, p50, p75 = _quartiles(sorted(grp))
        return SalaryRange(
            currency=currency,
            min=round(p25),
            max=round(p75),
            p50=round(p50),
            source=SalarySource.ESTIMATED,
            confidence=conf,
            estimator=f"{self.name}@{self.version}",
        )
