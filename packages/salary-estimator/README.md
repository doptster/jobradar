# jobradar-salary-estimator

Estimates a monthly salary range for jobs that don't list one.

| impl | how | when |
|---|---|---|
| `gbm` (default) | Gradient-boosted median regressor on log salary. The P25–P75 band is calibrated from 5-fold out-of-fold residuals. | ≥ 60 labelled jobs; otherwise falls back to `median` |
| `median` | Quartiles of listed salaries per (country, level), falling back to country | cold start |

- **Contract:** `jobradar_core.contracts.SalaryEstimator`
- **Training data:** every software job with a listed salary seen in the crawl
  (MyCareersFuture lists salaries on almost every posting), plus stored history.
- **Select:** `modules: { salary_estimator: { impl: gbm } }`

## Accuracy on real data (Nov 2026 crawl, 162 SG jobs with listed salaries, 5-fold CV)

| estimator | mean abs. % error | median abs. % error | true salary inside P25–P75 |
|---|---|---|---|
| median baseline | 31.4% | 27.8% | 45% |
| **gbm** | **26.3%** | **20.1%** | **54%** (target ≈ 50%) |

Reproduce with `scripts/eval_salary.py <sqlite db>`. Estimates are always labelled
`estimated` with a confidence level. Treat them as a negotiation reference point, not
as truth.
