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
