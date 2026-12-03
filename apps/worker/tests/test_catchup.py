from datetime import UTC, datetime

from jobradar_worker.catchup import cron_trigger, last_due, missed

WEEKLY = "0 2 * * 1"  # Mondays 02:00
TZ = "Asia/Kuala_Lumpur"  # UTC+8, so 02:00 MYT Monday = 18:00 UTC Sunday


def test_last_due_is_the_latest_monday_2am() -> None:
    now = datetime(2026, 12, 3, 9, 0, tzinfo=UTC)  # Thursday
    due = last_due(WEEKLY, TZ, now)
    assert due is not None
    assert due.astimezone(UTC) == datetime(2026, 11, 29, 18, 0, tzinfo=UTC)
    assert due.astimezone(due.tzinfo).strftime("%A %H:%M") == "Monday 02:00"


def test_missed_when_last_crawl_is_older_than_the_last_due_time() -> None:
    now = datetime(2026, 12, 3, 9, 0, tzinfo=UTC)
    assert missed(WEEKLY, TZ, datetime(2026, 11, 23, 18, 5, tzinfo=UTC), now)  # PC was off
    assert not missed(WEEKLY, TZ, datetime(2026, 11, 29, 18, 3, tzinfo=UTC), now)  # it ran
    assert not missed(WEEKLY, TZ, datetime(2026, 12, 1, 10, 0), now)  # naive = UTC; manual run


def test_new_install_does_not_crawl_on_its_own() -> None:
    assert not missed(WEEKLY, TZ, None, datetime(2026, 12, 3, tzinfo=UTC))


def test_weekdays_follow_cron_numbering() -> None:
    start = datetime(2026, 12, 3, tzinfo=UTC)  # a Thursday
    for cron, day in [
        ("0 2 * * 0", "Sunday"),
        ("0 2 * * 1", "Monday"),
        ("0 2 * * 6", "Saturday"),
        ("0 2 * * 7", "Sunday"),
        ("0 2 * * mon", "Monday"),
    ]:
        t = cron_trigger(cron, "UTC").get_next_fire_time(None, start)
        assert t is not None and t.strftime("%A") == day, cron
    weekdays = cron_trigger("0 9 * * 1-5", "UTC")
    t = weekdays.get_next_fire_time(None, datetime(2026, 12, 5, tzinfo=UTC))  # Saturday
    assert t is not None and t.strftime("%A") == "Monday"
