import os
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


def test_derived_estimates_count_as_unknown_pay_in_filters(session: Session) -> None:
    """A rough guess from another market's pay never hides a job (or lets one through)."""
    repo = JobRepo(session)
    low = _job("derived-low", 8000, 12000, SalarySource.ESTIMATED)
    assert low.salary_estimate
    low = low.model_copy(
        update={
            "salary_estimate": low.salary_estimate.model_copy(
                update={"derived_from": "SG", "derived_ratio": 0.4}
            )
        }
    )
    repo.upsert(low)
    session.commit()
    jobs, _ = repo.search(JobFilter(min_salary=18000))
    assert [j.title for j in jobs] == ["derived-low"]  # unknown pay, kept
    assert repo.search(JobFilter(min_salary=18000, include_unknown=False))[0] == []
    got = repo.get(low.fingerprint)
    assert got and got.salary_estimate and got.salary_estimate.derived_from == "SG"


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


def test_reposts_are_counted_and_filterable(session: Session) -> None:
    from datetime import UTC, datetime

    from jobradar_core.models import urgency, utcnow

    repo = JobRepo(session)
    j = _job("Head A", None, None, None).model_copy(
        update={"sources": ["mycareersfuture:1"], "posted_at": datetime(2026, 10, 1, tzinfo=UTC)}
    )
    repo.upsert(j)
    session.commit()
    assert repo.get(j.fingerprint).reposts == 0  # type: ignore[union-attr]
    repo.upsert(j)  # the same posting seen again: not a repost
    session.commit()
    assert repo.get(j.fingerprint).reposts == 0  # type: ignore[union-attr]
    # a new id on the same site
    j2 = j.model_copy(update={"sources": ["mycareersfuture:1", "mycareersfuture:2"]})
    repo.upsert(j2)
    session.commit()
    assert repo.get(j.fingerprint).reposts == 1  # type: ignore[union-attr]
    # first seen on another site: not a repost
    j3 = j2.model_copy(update={"sources": [*j2.sources, "greenhouse:9", "manual:abc"]})
    repo.upsert(j3)
    session.commit()
    assert repo.get(j.fingerprint).reposts == 1  # type: ignore[union-attr]
    # closed, then back
    repo.mark_inactive_except(set())
    session.commit()
    repo.upsert(j3.model_copy(update={"active": True}))
    session.commit()
    got = repo.get(j.fingerprint)
    assert got and got.reposts == 2
    # the posting date jumps 3 weeks
    repo.upsert(j3.model_copy(update={"posted_at": datetime(2026, 10, 22, tzinfo=UTC)}))
    session.commit()
    got = repo.get(j.fingerprint)
    assert got and got.reposts == 3
    u = urgency(got, datetime(2026, 12, 3, tzinfo=UTC))
    assert u and u.reposts == 3 and u.label.startswith("Reposted 3\u00d7, open ")
    # the filter: reposted 3x
    fresh = _job("Fresh B", None, None, None)
    repo.upsert(fresh)
    session.commit()
    titles = {x.title for x in repo.search(JobFilter(hard_to_fill=True))[0]}
    assert titles == {"Head A"}
    assert urgency(fresh, utcnow()) is None


def test_open_long_counts_only_against_what_is_usual() -> None:
    from datetime import UTC, datetime, timedelta

    from jobradar_core.models import company_key, urgency, usual_open_weeks

    now = datetime(2026, 12, 3, tzinfo=UTC)
    j = _job("Lead", None, None, None).model_copy(update={"posted_at": now - timedelta(weeks=14)})
    # the company keeps every role open ~13 weeks: 14 weeks is normal there
    assert urgency(j, now, usual_weeks=13) is None
    # its roles usually close in ~4 weeks: 14 is long
    u = urgency(j, now, usual_weeks=4)
    assert u and u.label == "Open 14 weeks (usually 4)"
    assert urgency(j.model_copy(update={"posted_at": now - timedelta(weeks=7)}), now, 2) is None
    rows = [(company_key("OKX"), now - timedelta(weeks=w)) for w in (20, 25, 30)]
    rows += [(company_key("Solo"), now - timedelta(weeks=30)), ("x", now - timedelta(weeks=1))]
    usual = usual_open_weeks(rows, now)
    assert usual["okx"] == 25 and usual["solo"] == usual[""] == 25  # few jobs: the market's


def test_saved_secret_is_encrypted_and_env_wins(
    session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    from jobradar_storage import EMAIL_PASSWORD, SecretStore, email_password, email_password_source
    from jobradar_storage.db import DocumentRow

    monkeypatch.setenv("JOBRADAR_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("JOBRADAR_SECRET_KEY", raising=False)
    monkeypatch.delenv("JOBRADAR_IMAP_PASSWORD", raising=False)
    cfg = SimpleNamespace(email=SimpleNamespace(password_env="JOBRADAR_IMAP_PASSWORD"))
    store = SecretStore(session)
    assert email_password(cfg, session) == "" and email_password_source(cfg, session) is None
    store.set(EMAIL_PASSWORD, "abcdefghijklmnop")
    session.commit()
    stored = " ".join(str(r.data) for r in session.query(DocumentRow).all())
    assert "abcdefghijklmnop" not in stored  # only ciphertext in the database
    key = tmp_path / "data" / "secret.key"
    assert key.exists()
    if os.name != "nt":  # Windows ignores POSIX modes; the folder's ACL applies there
        assert (key.stat().st_mode & 0o777) == 0o600
    assert email_password(cfg, session) == "abcdefghijklmnop"
    assert email_password_source(cfg, session) == "saved"
    monkeypatch.setenv("JOBRADAR_IMAP_PASSWORD", "from-env")
    assert (
        email_password(cfg, session) == "from-env" and email_password_source(cfg, session) == "env"
    )
    monkeypatch.delenv("JOBRADAR_IMAP_PASSWORD")
    key.write_bytes(b"x" * 10)  # lost or changed key: treated as not saved, no crash
    key.unlink()
    assert store.get(EMAIL_PASSWORD) is None
    store.set(EMAIL_PASSWORD, "again")
    store.delete(EMAIL_PASSWORD)
    assert email_password(cfg, session) == ""
