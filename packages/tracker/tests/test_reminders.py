from datetime import UTC, date, datetime, timedelta

from jobradar_core.models import Application, ApplicationStatus, LogEntry, StatusTransition
from jobradar_tracker import last_activity, reminders

TODAY = date(2026, 12, 3)


def _at(days_ago: int) -> datetime:
    return datetime(2026, 12, 3, 9, tzinfo=UTC) - timedelta(days=days_ago)


def _app(status: ApplicationStatus, applied_days_ago: int, **kw: object) -> Application:
    return Application(
        id=kw.pop("id", "a1"),  # type: ignore[arg-type]
        job_fingerprint="fp",
        status=status,
        created_at=_at(applied_days_ago),
        history=[StatusTransition(from_status=None, to_status=status, at=_at(applied_days_ago))],
        **kw,  # type: ignore[arg-type]
    )


def test_no_reply_after_a_week() -> None:
    r = reminders([_app(ApplicationStatus.APPLIED, 8)], {"a1": "Acme"}, TODAY)
    assert [x.kind for x in r] == ["no_reply"]
    assert "Acme" in r[0].text and "8 days" in r[0].text


def test_recent_activity_resets_the_clock() -> None:
    a = _app(ApplicationStatus.APPLIED, 30, log=[LogEntry(kind="email", text="hi", at=_at(2))])
    assert last_activity(a) == _at(2)
    assert reminders([a], {}, TODAY) == []


def test_ghosted_is_only_suggested() -> None:
    r = reminders([_app(ApplicationStatus.SCREENING, 25)], {}, TODAY)
    assert [x.kind for x in r] == ["ghosted"]
    assert r[0].suggest_status is ApplicationStatus.GHOSTED


def test_follow_up_date_and_interview_tomorrow() -> None:
    a = _app(
        ApplicationStatus.INTERVIEWING,
        3,
        follow_up_on=TODAY,
        log=[LogEntry(kind="interview", text="panel", on=TODAY + timedelta(days=1), at=_at(1))],
    )
    r = reminders([a], {"a1": "Acme"}, TODAY)
    assert [x.kind for x in r] == ["interview", "follow_up_due"]
    assert "tomorrow" in r[0].text


def test_follow_up_date_replaces_the_no_reply_nudge() -> None:
    a = _app(ApplicationStatus.APPLIED, 10, follow_up_on=TODAY + timedelta(days=2))
    assert reminders([a], {}, TODAY) == []


def test_saved_and_closed_apps_stay_quiet() -> None:
    apps = [
        _app(ApplicationStatus.SAVED, 40, id="s"),
        _app(ApplicationStatus.REJECTED, 40, id="r"),
    ]
    assert reminders(apps, {}, TODAY) == []
