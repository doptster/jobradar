from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from jobradar_analytics.news import JobRef
from jobradar_core.config import load_config
from jobradar_core.models import ApplicationStatus, Country, Job
from jobradar_orchestrator.boards import BoardSuggestion
from jobradar_orchestrator.digest import compose, last_sent, send_digest
from jobradar_storage import ApplicationRepo, JobRepo, make_engine, make_session_factory
from jobradar_storage.migrate import upgrade
from jobradar_tracker import Reminder

ROOT = Path(__file__).parents[3]
NOW = datetime(2026, 12, 7, 2, 30, tzinfo=UTC)  # a Monday


def _job(title: str, company: str = "Acme") -> Job:
    return Job(title=title, company=company, url=f"https://x/{title}", country=Country.MY)


def test_compose_lists_each_change_with_links() -> None:
    pick = _job("Staff Engineer")
    d = compose(
        since=NOW - timedelta(days=7),
        picks=[(pick, "fit 86, posted 3 days ago")],
        new_matches=12,
        due=[
            Reminder(
                application_id="a1",
                kind="follow_up_due",
                text="Follow up with Acme",
                due=NOW.date(),
            )
        ],
        closed=[JobRef(fingerprint="f2", title="Lead Engineer", company="Beta")],
        salaries=[],
        boards=[
            BoardSuggestion(
                key="wise", company="Wise", ats="greenhouse", board="wise", jobs=19, seen=2
            )
        ],
        hard=[(pick, "Reposted 2\u00d7, open 9 weeks (usually 4)")],
        base_url="https://jobs.example.com/",
    )
    assert d.subject == "JobRadar this week: 1 to apply to, 1 to do"
    assert [s.title for s in d.sections] == [
        "Apply now",
        "To do",
        "Closed",
        "Job boards found",
        "Hard to fill",
    ]
    assert d.text.startswith("12 new matching jobs since 30 Nov.")
    assert f"https://jobs.example.com/jobs/{pick.fingerprint}" in d.text
    assert "https://jobs.example.com/tracker/a1" in d.html and "<h3>Closed</h3>" in d.html
    assert not d.empty
    quiet = compose(
        since=NOW, picks=[], new_matches=0, due=[], closed=[], salaries=[], boards=[], hard=[]
    )
    assert quiet.empty and "No new matching jobs" in quiet.text
    assert (
        "<script"
        not in compose(
            since=NOW,
            picks=[(_job("<script>x</script>"), "y")],
            new_matches=1,
            due=[],
            closed=[],
            salaries=[],
            boards=[],
            hard=[],
        ).html
    )


class FakeNotifier:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []

    def send(self, subject: str, text: str, html: str | None = None) -> None:
        self.sent.append((subject, text))


def test_send_digest_once_a_week_and_only_when_on(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    url = f"sqlite:///{tmp_path}/d.db"
    monkeypatch.setenv("JOBRADAR_DB", url)
    upgrade()
    cfg = load_config(ROOT / "config" / "config.example.yaml")
    with make_session_factory(make_engine(url))() as s:
        j = _job("Lead Engineer")
        JobRepo(s).upsert(j)
        a = ApplicationRepo(s).create(j.fingerprint, ApplicationStatus.APPLIED)
        ApplicationRepo(s).set_details(
            a.id, contacts=None, follow_up_on=date(2026, 12, 6), clear_follow_up=False
        )
        s.commit()
        n = FakeNotifier()
        r = send_digest(cfg, s, NOW, notifier=n)
        assert not r.sent and "off" in r.reason and n.sent == []
        cfg.notify.enabled = True
        r = send_digest(cfg, s, NOW, notifier=n)
        assert r.sent and n.sent[0][0] == "JobRadar this week: 1 to do"
        assert "Follow up" in n.sent[0][1] and last_sent(s) == NOW
        r = send_digest(cfg, s, NOW + timedelta(days=2), notifier=n)
        assert not r.sent and r.reason == "Already sent this week." and len(n.sent) == 1
        # the Settings test button sends anyway, and doesn't count as this week's digest
        assert send_digest(cfg, s, NOW + timedelta(days=2), notifier=n, force=True).sent
        assert last_sent(s) == NOW
        # next week, with nothing due (follow-up set for next month): nothing is sent
        ApplicationRepo(s).set_details(
            a.id, contacts=None, follow_up_on=date(2027, 1, 10), clear_follow_up=False
        )
        s.commit()
        r = send_digest(cfg, s, NOW + timedelta(days=7), notifier=n)
        assert not r.sent and r.reason == "Nothing new since the last digest."


def test_applied_with_is_recorded_once(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from jobradar_core.models import ApplicationStatus, Job
    from jobradar_orchestrator import applied_with_all, record_applied_with
    from jobradar_storage import (
        ApplicationRepo,
        DocumentRepo,
        JobRepo,
        make_engine,
        make_session_factory,
    )
    from jobradar_storage.db import Base

    eng = make_engine(f"sqlite:///{tmp_path}/a.db")
    Base.metadata.create_all(eng)
    with make_session_factory(eng)() as s:
        job = Job(title="Staff Engineer", company="Acme", url="u", sources=["greenhouse:1"])
        JobRepo(s).upsert(job)
        DocumentRepo(s).save("resume", {"text": "cv"})
        DocumentRepo(s).save("tailored_resume", {"x": 1}, job_fingerprint=job.fingerprint)
        app = ApplicationRepo(s).create(job.fingerprint, ApplicationStatus.APPLIED)
        snap = record_applied_with(s, app.id, job.fingerprint)
        assert (
            snap
            and snap["tailored"]
            and not snap["cover_letter"]
            and snap["source"] == "greenhouse"
        )
        assert snap["resume"].startswith("Resume of ")
        DocumentRepo(s).save("resume", {"text": "cv v2"})
        assert record_applied_with(s, app.id, job.fingerprint) is None  # first snapshot stays
        assert applied_with_all(s)[app.id]["resume"] == snap["resume"]
