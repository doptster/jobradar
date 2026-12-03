"""GBMSalaryEstimator: implements `jobradar_core.contracts.SalaryEstimator`.

A HistGradientBoosting median regressor on log monthly salary, trained on jobs with
*listed* salaries (MyCareersFuture is the main supply). Features: country, level,
IC/management track, title family, remote, top skills.

The P25-P75 band is *calibrated*, not modelled: 5-fold out-of-fold residuals give the
empirical 25th/75th percentile error, so ~50% of true salaries fall inside the band
(direct quantile models were badly over-confident on small real datasets).

Confidence:
  high    >= 500 rows from the job's country and relative band width <= 0.35
  medium  >= 60 rows from the job's country and width <= 0.8
  low     otherwise
No estimate is made for a country with fewer than `min_country` labelled rows: pay
differs too much between markets (e.g. SG vs MY) to extrapolate honestly.
Below `min_train` rows overall it falls back to group medians. So does a country with fewer
than `min_model_country` rows (low confidence): its few rows (often alert emails and your own
data points, with no job description) can't teach the model that market, which then drifts
towards the big one. Medians use only that country's own salaries.
"""

from __future__ import annotations

import logging

import numpy as np
from jobradar_core.models import Confidence, Job, SalaryRange, SalarySource
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.model_selection import KFold, cross_val_predict

from .features import Featurizer, monthly_mid
from .median import MedianSalaryEstimator

log = logging.getLogger(__name__)


class GBMSalaryEstimator:
    name = "gbm"
    version = "0.2.0"

    def __init__(
        self,
        min_train: int = 60,
        min_country: int = 20,
        min_model_country: int = 60,
        top_skills: int = 40,
        seed: int = 0,
        **_: object,
    ) -> None:
        self.min_train, self.min_country, self.seed = min_train, min_country, seed
        self.min_model_country = min_model_country
        self.per_country: dict[str, int] = {}
        self.feat = Featurizer(top_skills)
        self.model: HistGradientBoostingRegressor | None = None
        self.band: tuple[float, float] = (0.0, 0.0)  # log-residual P25, P75
        self.fallback = MedianSalaryEstimator()
        self.n_train = 0
        self.currency: str | None = None

    def fit(self, labelled: list[Job]) -> None:
        rows = [(j, v) for j in labelled if (v := monthly_mid(j)) and v > 0]
        self.fallback.fit([j for j, _ in rows])
        self.n_train, self.model = len(rows), None
        self.per_country = {}
        for j, _ in rows:
            self.per_country[j.country.value] = self.per_country.get(j.country.value, 0) + 1
        if not rows:
            return
        assert rows[0][0].salary is not None
        self.currency = rows[0][0].salary.currency
        if len(rows) < self.min_train:
            log.info("salary: %d labelled jobs < %d, using medians", len(rows), self.min_train)
            return
        jobs = [j for j, _ in rows]
        x = self.feat.fit(jobs).transform(jobs)
        y = np.log(np.asarray([v for _, v in rows]))
        model = HistGradientBoostingRegressor(
            loss="absolute_error",
            max_iter=200,
            learning_rate=0.05,
            max_leaf_nodes=15,
            min_samples_leaf=max(5, len(rows) // 50),
            random_state=self.seed,
        )
        oof = cross_val_predict(model, x, y, cv=KFold(5, shuffle=True, random_state=self.seed))
        resid = y - oof
        self.band = (float(np.quantile(resid, 0.25)), float(np.quantile(resid, 0.75)))
        self.model = model.fit(x, y)
        log.info("salary: trained GBM on %d labelled jobs, band=%s", len(rows), self.band)

    def _confidence(self, n_country: int, lo: float, mid: float, hi: float) -> Confidence:
        width = (hi - lo) / mid if mid else 9.0
        if n_country >= 500 and width <= 0.35:
            return Confidence.HIGH
        if n_country >= 60 and width <= 0.8:
            return Confidence.MEDIUM
        return Confidence.LOW

    def estimate(self, job: Job, currency: str) -> SalaryRange | None:
        if self.currency and currency != self.currency:
            return None
        n_country = self.per_country.get(job.country.value, 0)
        if n_country < self.min_country:
            return None  # no honest basis for this market
        if self.model is None or n_country < self.min_model_country:
            est = self.fallback.estimate(job, currency)  # this market's own salaries only
            if est is None:
                return None
            update: dict[str, object] = {"estimator": f"{self.name}@{self.version}"}
            if n_country < self.min_model_country:
                update["confidence"] = Confidence.LOW
            return est.model_copy(update=update)
        pred = float(self.model.predict(self.feat.transform([job]))[0])
        lo, mid, hi = (float(np.exp(pred + d)) for d in (self.band[0], 0.0, self.band[1]))
        return SalaryRange(
            currency=currency,
            min=round(lo),
            max=round(hi),
            p50=round(mid),
            source=SalarySource.ESTIMATED,
            confidence=self._confidence(n_country, lo, mid, hi),
            estimator=f"{self.name}@{self.version}",
        )
