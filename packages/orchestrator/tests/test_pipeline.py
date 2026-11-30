"""Pipeline test with in-memory fake plugins: proves stages are swappable via registry."""

from collections.abc import Iterable
from pathlib import Path

import pytest
from jobradar_core import registry
from jobradar_core.config import AppConfig, ModuleChoice
from jobradar_core.contracts import TitleInfo
from jobradar_core.events import EventBus, JobDiscovered
from jobradar_core.models import (
    Country,
    FitScore,
    Job,
    Level,
    RawJob,
    SalaryRange,
    SalarySource,
    SearchQuery,
    Track,
)
from jobradar_orchestrator import CrawlPipeline
from jobradar_storage import JobRepo, make_engine, make_session_factory
from jobradar_storage.migrate import upgrade
from sqlalchemy.orm import Session


class FakeExpander:
    name, version = "fake", "1"

    def expand(self, seeds: list[str], levels: list[Level]) -> list[str]:
        return [*seeds, "Staff Engineer"]

    def classify(self, title: str, description: str = "") -> TitleInfo:
        t = title.lower()
        level = Level.STAFF if "staff" in t else Level.LEAD if "lead" in t else Level.UNKNOWN
        fam = "swe" if "engineer" in t else None
        return TitleInfo(family=fam, level=level, track=Track.IC)


class FakeNormalizer:
    name, version = "fake", "1"

    def __init__(self, **options: object) -> None:  # receives currency from config
        self.options = options

    def normalize(self, r: RawJob) -> Job:
        return Job(
            title=r.title,
            company=r.company,
            url=r.url,
            country=r.country_hint or Country.OTHER,
            description=r.description,
            sources=[f"{r.source}:{r.external_id}"],
        )


class FakeDeduper:
    name, version = "fake", "1"

    def dedupe(self, incoming: list[Job], existing: dict[str, Job]) -> list[Job]:
        return list({j.fingerprint: j for j in incoming}.values())


class FakeSkills:
    name, version = "fake", "1"

    def extract(self, text: str) -> list[str]:
        return ["python"] if "python" in text.lower() else []


class FakeScorer:
    name, version = "fake", "1"

    def score(self, profile: object, prefs: object, job: Job) -> "FitScore":
        return FitScore(score=80 if job.level is Level.STAFF else 40, impl="fake@1")


class FakeSource:
    name, version, supports_query = "fakeboard", "1", False
    calls = 0

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail

    def search(self, query: SearchQuery) -> Iterable[RawJob]:
        FakeSource.calls += 1
        if self.fail:
            raise RuntimeError("boom")
        mk = lambda i, t, c: RawJob(  # noqa: E731
            source=self.name,
            external_id=i,
            url=f"https://x/{i}",
            title=t,
            company="Acme",
            country_hint=c,
            description="python",
        )
        return [
            mk("1", "Staff Engineer", Country.SG),
            mk("2", "Lead Engineer", Country.MY),
            mk("3", "Staff Engineer", Country.OTHER),  # wrong region
            mk("4", "Product Designer", Country.SG),  # wrong family
            mk("5", "Software Engineer Intern", Country.SG),  # excluded keyword
        ]


@pytest.fixture(autouse=True)
def plugins() -> None:
    for kind, f in [
        ("title_expander", FakeExpander),
        ("normalizer", FakeNormalizer),
        ("deduper", FakeDeduper),
        ("skill_extractor", FakeSkills),
        ("sources", FakeSource),
        ("fit_scorer", FakeScorer),
    ]:
        registry.register(kind, "fake" if kind != "sources" else "fakeboard", f)


def _cfg(**source_opts: object) -> AppConfig:
    fake = {"impl": "fake"}
    return AppConfig.model_validate(
        {
            "search": {
                "titles": ["Lead Engineer"],
                "levels": ["lead", "staff"],
                "regions": [{"country": "MY"}, {"country": "SG", "remote": False}],
                "exclude_keywords": ["intern"],
            },
            "sources": {"fakeboard": {"enabled": True, **source_opts}},
            "modules": {
                k: fake for k in ["title_expander", "normalizer", "deduper", "skill_extractor"]
            }
            | {"salary_estimator": {"impl": "none"}, "fit_scorer": {"impl": "fake"}},
        }
    )


@pytest.fixture()
def session(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Session:
    url = f"sqlite:///{tmp_path}/p.db"
    monkeypatch.setenv("JOBRADAR_DB", url)
    upgrade()
    return make_session_factory(make_engine(url))()


def test_run_filters_enriches_and_stores(session: Session) -> None:
    bus, events = EventBus(), []
    bus.subscribe(JobDiscovered, events.append)
    FakeSource.calls = 0
    res = CrawlPipeline(_cfg(), session, bus).run()
    assert FakeSource.calls == 1  # full-board source is queried once, filtered locally
    assert (res.fetched, res.kept, res.discovered) == (5, 2, 2)
    jobs, _ = JobRepo(session).search(__import__("jobradar_storage").repositories.JobFilter())
    assert {(j.title, j.level, tuple(j.skills)) for j in jobs} == {
        ("Staff Engineer", Level.STAFF, ("python",)),
        ("Lead Engineer", Level.LEAD, ("python",)),
    }
    assert len(events) == 2 and res.scored == 2
    from jobradar_storage import JobFilter

    top = JobRepo(session).search_scored(JobFilter(fit_impl="fake@1", sort="fit"))[0][0]
    assert top.job.title == "Staff Engineer" and top.fit and top.fit.score == 80

    res2 = CrawlPipeline(_cfg(), session, bus).run()
    assert (res2.discovered, res2.updated) == (0, 2)


def test_failing_source_is_isolated_and_does_not_expire(session: Session) -> None:
    CrawlPipeline(_cfg(), session).run()
    res = CrawlPipeline(_cfg(fail=True), session).run()
    assert "fakeboard" in res.errors and res.deactivated == 0


class FakeSalary:
    name, version = "fake", "1"
    trained_on = 0

    def fit(self, labelled: list[Job]) -> None:
        FakeSalary.trained_on = len(labelled)

    def estimate(self, job: Job, currency: str) -> "SalaryRange":
        return SalaryRange(currency=currency, min=1, max=2, source=SalarySource.ESTIMATED)


def test_salary_estimates_fill_gaps(session: Session) -> None:
    registry.register("salary_estimator", "fake", FakeSalary)
    cfg = _cfg()
    cfg.modules.salary_estimator = ModuleChoice(impl="fake")
    CrawlPipeline(cfg, session).run()
    jobs, _ = JobRepo(session).search(__import__("jobradar_storage").JobFilter())
    assert jobs and all(j.salary_estimate and j.salary_estimate.source == "estimated" for j in jobs)
    sg = next(j for j in jobs if j.country is Country.SG)
    assert sg.salary_estimate and sg.salary_estimate.local_currency == "SGD"
    assert (
        sg.salary_estimate.local_max is not None and sg.salary_estimate.local_max < 2
    )  # MYR 2 -> SGD
