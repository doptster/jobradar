from pathlib import Path

import pytest
from jobradar_core import registry
from jobradar_core.config import load_config
from jobradar_core.events import EventBus, StatusChanged
from jobradar_core.models import (
    ApplicationStatus,
    Country,
    Job,
    SalaryPeriod,
    SalaryRange,
    SalarySource,
)

EXAMPLE = Path(__file__).parents[3] / "config" / "config.example.yaml"


def test_example_config_loads(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JOBRADAR_DB", "sqlite:///x.db")
    cfg = load_config(EXAMPLE)
    assert cfg.search.titles
    assert {r.country for r in cfg.search.regions} >= {Country.MY, Country.SG}
    assert "mycareersfuture" in cfg.enabled_sources()
    assert "linkedin" not in cfg.enabled_sources()  # opt-in only
    assert cfg.storage.database_url == "sqlite:///x.db"


def test_fingerprint_stable_across_formatting() -> None:
    a = Job(title="Staff Engineer", company="Acme Pte. Ltd.", url="u1", country=Country.SG)
    b = Job(title="staff  engineer", company="ACME Pte Ltd", url="u2", country=Country.SG)
    assert a.fingerprint == b.fingerprint


def test_effective_salary_prefers_listed() -> None:
    est = SalaryRange(currency="MYR", min=1, max=2, source=SalarySource.ESTIMATED)
    job = Job(title="t", company="c", url="u", salary_estimate=est)
    assert job.effective_salary() == est
    assert job.effective_salary(include_estimated=False) is None


def test_annual_to_monthly() -> None:
    r = SalaryRange(currency="SGD", min=120000, max=180000, period=SalaryPeriod.ANNUAL).monthly()
    assert (r.min, r.max, r.period) == (10000, 15000, SalaryPeriod.MONTHLY)


def test_event_bus() -> None:
    bus, got = EventBus(), []
    bus.subscribe(StatusChanged, got.append)
    ev = StatusChanged(
        application_id="a",
        job_fingerprint="f",
        from_status=None,
        to_status=ApplicationStatus.INTERVIEWING,
    )
    bus.publish(ev)
    assert got == [ev]


def test_registry_manual_and_missing() -> None:
    registry.register("fit_scorer", "dummy", dict)
    assert registry.create("fit_scorer", "dummy", a=1) == {"a": 1}
    assert "dummy" in registry.available("fit_scorer")
    with pytest.raises(registry.PluginNotFound):
        registry.load("fit_scorer", "nope")


def test_effective_config_overlays_preferences(monkeypatch: pytest.MonkeyPatch) -> None:
    from jobradar_core.config import editable_view, effective_config

    monkeypatch.setenv("JOBRADAR_DB", "sqlite:///x.db")
    base = load_config(EXAMPLE)
    assert effective_config(base, None) is base
    prefs = {
        "search": {
            "titles": ["Head of Engineering"],
            "regions": [{"country": "SG"}],
            "salary": {"currency": "SGD", "min_monthly": 15000},
        },
        "sources": {"greenhouse": {"boards": ["stripe"]}, "linkedin": True},
        "fit_weights": {"skills": 0.5},
    }
    cfg = effective_config(base, prefs)
    assert cfg.search.titles == ["Head of Engineering"] and cfg.search.salary.currency == "SGD"
    assert cfg.sources["greenhouse"].model_dump()["boards"] == ["stripe"]
    assert cfg.sources["linkedin"].enabled is True
    assert cfg.sources["mycareersfuture"].enabled  # untouched sources survive
    assert cfg.modules.fit_scorer.model_dump()["weights"] == {"skills": 0.5}
    assert cfg.storage == base.storage and cfg.llm == base.llm  # operator sections untouched
    assert editable_view(cfg).fit_weights == {"skills": 0.5}
    view = editable_view(cfg)
    assert all(
        getattr(view, s) is not None for s in ("profile", "search", "sources", "schedule", "email")
    )


def test_ghost_needs_two_signals() -> None:
    from datetime import UTC, datetime, timedelta

    from jobradar_core.models import Job, SalaryRange, ghost

    now = datetime(2026, 12, 5, tzinfo=UTC)
    old = now - timedelta(days=120)
    base = dict(
        title="Engineer",
        company="Acme",
        url="u",
        description="x" * 2000,
        skills=["python", "go", "kafka"],
        salary=SalaryRange(currency="MYR", min=1, max=2),
    )
    assert ghost(Job(**base, first_seen=old), now) is None  # open long, nothing else
    half_year = ghost(Job(**base, first_seen=now - timedelta(days=200)), now)
    assert half_year and half_year.reasons == ["open 28 weeks"]  # on its own
    g = ghost(Job(**base, first_seen=old, reposts=3), now)
    assert (
        g and g.reasons == ["open 17 weeks", "reposted 3\u00d7"] and g.label == "May not be active"
    )
    generic = {**base, "salary": None, "skills": [], "description": "Join us!"}
    assert ghost(Job(**generic, first_seen=now - timedelta(days=5)), now) is None
    quiet = ghost(
        Job(**generic, first_seen=now - timedelta(days=70)), now, now - timedelta(days=70)
    )
    assert quiet and quiet.reasons == [
        "no pay listed and a generic description",
        "the company hasn't posted a new job in 10 weeks",
    ]
    closed = ghost(Job(**generic, first_seen=now, valid_through=now - timedelta(days=3)), now)
    assert closed and closed.reasons[-1] == "its closing date passed (02 Dec)"


def test_salary_floor_per_country() -> None:
    from jobradar_core.config import CountryFloor, SalaryPref
    from jobradar_core.fx import convert

    sp = SalaryPref(currency="MYR", min_monthly=15000)
    assert sp.floor("SG") == 15000 and sp.floor() == 15000  # one minimum everywhere
    sp = SalaryPref(
        currency="MYR",
        min_monthly=15000,
        by_country={"SG": CountryFloor(min_monthly=12000), "MY": CountryFloor(min_monthly=None)},
    )
    assert sp.floor("SG") == convert(12000, "SGD", "MYR")  # SG minimum in SGD by default
    assert sp.floor("MY") == 15000  # blank: falls back to the overall minimum
    assert sp.floor("OTHER") == 15000 and sp.country_floor("MY") is None
    sp.by_country["MY"] = CountryFloor(min_monthly=18000, currency="MYR")
    assert sp.floor("MY") == 18000
