from collections.abc import Iterator
from pathlib import Path

import pytest
from jobradar_core.models import (
    ApplicationStatus,
    Country,
    Job,
    Level,
    SalaryRange,
    SalarySource,
    StatusTransition,
)
from jobradar_storage import ApplicationRepo, JobRepo, make_engine, make_session_factory
from jobradar_storage.migrate import upgrade
from jobradar_storage.repositories import JobFilter
from sqlalchemy import inspect
from sqlalchemy.orm import Session


@pytest.fixture()
def session(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Session]:
    url = f"sqlite:///{tmp_path}/t.db"
    monkeypatch.setenv("JOBRADAR_DB", url)
    upgrade()  # exercises the real migrations, not create_all
    engine = make_engine(url)
    assert {"jobs", "applications", "status_transitions", "crawl_runs"} <= set(
        inspect(engine).get_table_names()
    )
    with make_session_factory(engine)() as s:
        yield s


def _job(title: str, lo: float | None, hi: float | None, src: SalarySource | None) -> Job:
    sal = SalaryRange(currency="MYR", min=lo, max=hi, source=src) if src else None
    return Job(
        title=title,
        company="Acme",
        url=f"https://x/{title}",
        country=Country.MY,
        level=Level.STAFF,
        salary=sal if src is SalarySource.LISTED else None,
        salary_estimate=sal if src is SalarySource.ESTIMATED else None,
    )


def test_upsert_and_salary_filter(session: Session) -> None:
    repo = JobRepo(session)
    assert repo.upsert(_job("listed-high", 20000, 26000, SalarySource.LISTED))
    repo.upsert(_job("listed-low", 8000, 10000, SalarySource.LISTED))
    repo.upsert(_job("estimated-high", 19000, 24000, SalarySource.ESTIMATED))
    repo.upsert(_job("unknown", None, None, None))
    assert not repo.upsert(_job("unknown", None, None, None))  # same fingerprint -> update
    session.commit()

    def titles(**kw: object) -> set[str]:
        jobs, _ = repo.search(JobFilter(min_salary=18000, **kw))  # type: ignore[arg-type]
        return {j.title for j in jobs}

    assert titles() == {"listed-high", "estimated-high", "unknown"}
    assert titles(include_unknown=False) == {"listed-high", "estimated-high"}
    assert titles(include_estimated=False, include_unknown=False) == {"listed-high"}


def test_application_transitions(session: Session) -> None:
    job = _job("t", None, None, None)
    JobRepo(session).upsert(job)
    apps = ApplicationRepo(session)
    a = apps.create(job.fingerprint, ApplicationStatus.SAVED)
    apps.save_transition(
        a.id, StatusTransition(from_status=a.status, to_status=ApplicationStatus.APPLIED)
    )
    session.commit()
    got = apps.get(a.id)
    assert got and got.status is ApplicationStatus.APPLIED
    assert [t.to_status for t in got.history] == [
        ApplicationStatus.SAVED,
        ApplicationStatus.APPLIED,
    ]


def test_fit_scores_join_sort_and_filter(session: Session) -> None:
    from jobradar_core.models import FitScore
    from jobradar_storage import FitScoreRepo

    repo, fits = JobRepo(session), FitScoreRepo(session)
    a, b, c = (_job(t, None, None, None) for t in ("a", "b", "c"))
    for j in (a, b, c):
        repo.upsert(j)
    fits.upsert(a.fingerprint, FitScore(score=40, impl="rule@1"))
    fits.upsert(b.fingerprint, FitScore(score=90, impl="rule@1"))
    fits.upsert(b.fingerprint, FitScore(score=10, impl="other@2"))  # other impl ignored
    session.commit()
    items, total = repo.search_scored(JobFilter(fit_impl="rule@1", sort="fit"))
    assert [i.job.title for i in items] == ["b", "a", "c"] and total == 3
    assert items[0].fit and items[0].fit.score == 90 and items[2].fit is None
    items, total = repo.search_scored(JobFilter(fit_impl="rule@1", min_fit=50))
    assert [i.job.title for i in items] == ["b"] and total == 1


def test_documents_latest_per_kind_and_job(session: Session) -> None:
    from jobradar_storage import DocumentRepo

    docs = DocumentRepo(session)
    docs.save("resume", {"v": 1})
    docs.save("resume", {"v": 2})
    docs.save("tailoring", {"t": 1}, job_fingerprint="fp")
    session.commit()
    assert docs.latest("resume") == {"v": 2}
    assert docs.latest("tailoring", "fp") == {"t": 1}
    assert docs.latest("tailoring") is None and docs.latest("tailoring", "other") is None


def test_salary_changes_closing_and_seen_after(session: Session) -> None:
    from datetime import timedelta

    from jobradar_core.models import utcnow

    repo = JobRepo(session)
    j = _job("Staff A", None, None, None)
    repo.upsert(j)
    session.commit()
    assert repo.get(j.fingerprint).salary_changed_at is None  # type: ignore[union-attr]
    # a re-crawl that finds the same (no) salary changes nothing
    repo.upsert(j)
    session.commit()
    assert repo.get(j.fingerprint).salary_changed_at is None  # type: ignore[union-attr]
    # a salary appears
    paid = j.model_copy(update={"salary": SalaryRange(currency="MYR", min=20000, max=25000)})
    repo.upsert(paid)
    session.commit()
    got = repo.get(j.fingerprint)
    assert got and got.salary_changed_at and got.prev_salary is None
    # the next crawl keeps that record
    repo.upsert(paid)
    session.commit()
    again = repo.get(j.fingerprint)
    assert again and again.salary_changed_at == got.salary_changed_at
    # it changes
    repo.upsert(
        paid.model_copy(update={"salary": SalaryRange(currency="MYR", min=22000, max=26000)})
    )
    session.commit()
    ch = repo.get(j.fingerprint)
    assert ch and ch.prev_salary and ch.prev_salary.min == 20000
    # closing and reappearing
    repo.mark_inactive_except(set())
    session.commit()
    closed = repo.get(j.fingerprint)
    assert closed and not closed.active and closed.closed_at
    repo.upsert(closed.model_copy(update={"active": True}))
    session.commit()
    assert repo.get(j.fingerprint).closed_at is None  # type: ignore[union-attr]
    # seen_after filters by first_seen
    soon = utcnow() + timedelta(hours=1)
    later = _job("Staff B", None, None, None).model_copy(update={"first_seen": soon})
    repo.upsert(later)
    session.commit()
    cut = soon - timedelta(minutes=30)
    _, n = repo.search_scored(JobFilter(seen_after=cut, show_hidden=True))
    assert n == 1
    _, n = repo.search_scored(JobFilter(seen_after=soon, show_hidden=True))
    assert n == 0
