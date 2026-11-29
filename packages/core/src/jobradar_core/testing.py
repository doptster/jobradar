"""Reusable contract checks. Every implementation's test-suite calls these, so a new
version of a module (v2 scorer, new source...) is guaranteed drop-in compatible.
"""

from __future__ import annotations

from .config import SearchPrefs
from .contracts import FitScorer, JobSource, SalaryEstimator, TitleExpander
from .models import Country, FitScore, Job, Level, Profile, RawJob, SalaryRange, SearchQuery


def _has_identity(impl: object) -> None:
    assert isinstance(getattr(impl, "name", None), str) and impl.name  # type: ignore[attr-defined]
    assert isinstance(getattr(impl, "version", None), str) and impl.version  # type: ignore[attr-defined]


def check_job_source(src: JobSource, query: SearchQuery | None = None) -> list[RawJob]:
    assert isinstance(src, JobSource)
    _has_identity(src)
    q = query or SearchQuery(title="Engineer", country=Country.SG)
    jobs = list(src.search(q))
    for j in jobs:
        assert isinstance(j, RawJob)
        assert j.source == src.name
        assert j.external_id and j.url and j.title and j.company
    assert len({j.external_id for j in jobs}) == len(jobs), "external_id must be unique"
    return jobs


def check_title_expander(exp: TitleExpander) -> None:
    assert isinstance(exp, TitleExpander)
    _has_identity(exp)
    out = exp.expand(["Software Engineer"], [Level.SENIOR, Level.STAFF])
    assert out and all(isinstance(t, str) for t in out)
    assert len(out) == len({t.lower() for t in out}), "expanded titles must be unique"
    info = exp.classify("Senior Software Engineer")
    assert info.level is Level.SENIOR


def check_fit_scorer(scorer: FitScorer, profile: Profile, prefs: SearchPrefs, job: Job) -> FitScore:
    assert isinstance(scorer, FitScorer)
    _has_identity(scorer)
    fs = scorer.score(profile, prefs, job)
    assert 0 <= fs.score <= 100
    assert fs.impl == f"{scorer.name}@{scorer.version}"
    assert fs.score == scorer.score(profile, prefs, job).score, "scoring must be deterministic"
    return fs


def check_salary_estimator(est: SalaryEstimator, train: list[Job], job: Job) -> SalaryRange | None:
    assert isinstance(est, SalaryEstimator)
    _has_identity(est)
    est.fit(train)
    r = est.estimate(job, "MYR")
    if r is not None:
        assert r.source == "estimated"
        assert r.currency == "MYR"
        assert r.min is None or r.max is None or r.min <= r.max
    return r
