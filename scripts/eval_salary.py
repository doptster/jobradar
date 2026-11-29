#!/usr/bin/env python3
"""Evaluate salary estimators on the real crawl: 5-fold CV over listed-salary jobs."""

import json
import random
import sqlite3
import sys

from jobradar_core.models import Job
from jobradar_salary_estimator import GBMSalaryEstimator, MedianSalaryEstimator
from jobradar_salary_estimator.features import monthly_mid

rows = [
    Job.model_validate(json.loads(d))
    for (d,) in sqlite3.connect(sys.argv[1]).execute(
        "select data from jobs where salary_source='listed'"
    )
]
random.Random(0).shuffle(rows)
print("labelled jobs:", len(rows))
for cls in (MedianSalaryEstimator, GBMSalaryEstimator):
    errs, inside, conf = [], 0, {}
    for k in range(5):
        test = rows[k::5]
        train = [r for i, r in enumerate(rows) if i % 5 != k]
        est = cls()
        est.fit(train)
        for j in test:
            r = est.estimate(j.model_copy(update={"salary": None}), "MYR")
            if not r:
                continue
            t = monthly_mid(j)
            errs.append(abs(r.p50 - t) / t)
            inside += r.min <= t <= r.max
            conf[r.confidence.value] = conf.get(r.confidence.value, 0) + 1
    errs.sort()
    print(
        f"{cls.__name__:24} n={len(errs)} MAPE={sum(errs) / len(errs):.1%} median APE={errs[len(errs) // 2]:.1%} P25-P75 coverage={inside / len(errs):.0%} conf={conf}"
    )
