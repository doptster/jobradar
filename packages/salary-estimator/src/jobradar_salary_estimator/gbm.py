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
differs too much between markets (e.g. SG vs MY) to extrapolate honestly. Unless you opt in
to deriving it (`derive: {MY: {from: SG, ratio: auto}}`): then such a country's estimate is
the other country's estimate for the same job times a ratio, always low confidence and labelled
with its source. `ratio: auto` fits the ratio to the country's own few listed salaries (the
median of listed pay ÷ the source country's estimate for that job; at least
`min_calibration` of them); a number sets it yourself.
Below `min_train` rows overall it falls back to group medians. So does a country with fewer
than `min_model_country` rows (low confidence): its few rows (often alert emails and your own
data points, with no job description) can't teach the model that market, which then drifts
towards the big one. Medians use only that country's own salaries.
"""

from __future__ import annotations

import logging
import statistics
from typing import Any

import numpy as np
from jobradar_core.models import Confidence, Country, Job, SalaryRange, SalarySource
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.model_selection import KFold, cross_val_predict

from .features import Featurizer, monthly_mid
from .median import MedianSalaryEstimator

log = logging.getLogger(__name__)

#: A fitted ratio outside this range means the few listed salaries disagree with the source
#: market too much to trust; no derived estimates then.
RATIO_BOUNDS = (0.15, 1.5)


class GBMSalaryEstimator:
    name = "gbm"
    version = "0.3.0"

    def __init__(
        self,
        min_train: int = 60,
        min_country: int = 20,
        min_model_country: int = 60,
        top_skills: int = 40,
        seed: int = 0,
        derive: dict[str, dict[str, Any]] | None = None,
        min_calibration: int = 3,
        **_: object,
    ) -> None:
        self.min_train, self.min_country, self.seed = min_train, min_country, seed
        self.min_model_country = min_model_country
        # {"MY": {"from": "SG", "ratio": "auto" | 0.5}}
        self.derive = {k.upper(): v for k, v in (derive or {}).items()}
        self.min_calibration = min_calibration
        self.ratios: dict[str, tuple[float, int]] = {}  # country -> (ratio, rows it came from)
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
        self.per_country, self.ratios = {}, {}
        for j, _ in rows:
            self.per_country[j.country.value] = self.per_country.get(j.country.value, 0) + 1
        if not rows:
            return
        assert rows[0][0].salary is not None
        self.currency = rows[0][0].salary.currency
        if len(rows) < self.min_train:
            log.info("salary: %d labelled jobs < %d, using medians", len(rows), self.min_train)
        else:
            self._fit_model(rows)
        self._fit_ratios(rows)

    def _fit_ratios(self, rows: list[tuple[Job, float]]) -> None:
        """The pay ratio of each derived country to its source, set or fitted."""
        for country, rule in self.derive.items():
            ratio = rule.get("ratio", "auto")
            if ratio != "auto":
                self.ratios[country] = (float(ratio), 0)
                continue
            try:
                src = Country(str(rule.get("from", "")).upper())
            except ValueError:
                log.warning("salary: derive %s from %r: unknown country", country, rule.get("from"))
                continue
            fits = []
            for j, pay in rows:
                if j.country.value != country:
                    continue
                base = self._own(j.model_copy(update={"country": src}), self.currency)
                if base is not None and base.p50:
                    fits.append(pay / base.p50)
            # one salary far off the source market is a typo or a wrong period ("1,000/mo"
            # for a team lead), not a market signal
            sane = [f for f in fits if RATIO_BOUNDS[0] <= f <= RATIO_BOUNDS[1]]
            if len(sane) < len(fits):
                log.info("salary: ignoring %d odd %s salaries", len(fits) - len(sane), country)
            fits = sane
            if len(fits) < self.min_calibration:
                n, need = len(fits), self.min_calibration
                log.info("salary: %d %s salaries to fit a ratio to, need %d", n, country, need)
                continue
            r = statistics.median(fits)
            if not RATIO_BOUNDS[0] <= r <= RATIO_BOUNDS[1]:
                log.warning("salary: %s/%s ratio %.2f looks wrong; not deriving", country, src, r)
                continue
            self.ratios[country] = (round(r, 2), len(fits))
            log.info("salary: %s = %s pay x %.2f (fitted on %d)", country, src, r, len(fits))

    def derivation(self, country: str) -> dict[str, Any] | None:
        """How estimates for `country` are derived (after fit), or None."""
        rule = self.derive.get(country)
        if rule is None or country not in self.ratios:
            return None
        ratio, n = self.ratios[country]
        return {"from": str(rule.get("from", "")).upper(), "ratio": ratio, "fitted_on": n}

    def _fit_model(self, rows: list[tuple[Job, float]]) -> None:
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
        own = self._own(job, currency)
        if own is not None:
            return own
        how = self.derivation(job.country.value)
        if how is None:
            return None  # no honest basis for this market
        try:
            src = Country(how["from"])
        except ValueError:
            return None
        base = self._own(job.model_copy(update={"country": src}), currency)
        if base is None:
            return None
        r = how["ratio"]

        def scale(v: float | None) -> float | None:
            return None if v is None else round(v * r)

        return base.model_copy(
            update={
                "min": scale(base.min),
                "max": scale(base.max),
                "p50": scale(base.p50),
                "confidence": Confidence.LOW,
                "derived_from": src.value,
                "derived_ratio": r,
            }
        )

    def _own(self, job: Job, currency: str | None) -> SalaryRange | None:
        """An estimate from the job's own market, or None when it has too little data."""
        currency = currency or self.currency or ""
        n_country = self.per_country.get(job.country.value, 0)
        if n_country < self.min_country:
            return None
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
