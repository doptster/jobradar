"""Catch up on a crawl missed while the computer was off.

The scheduler keeps its timetable in memory, so a weekly crawl due at 02:00 on Monday never
happens if the PC was off then. On start, the worker compares the latest crawl with the most
recent time the schedule said to crawl, and runs one now if that time was missed.
A brand-new install (no crawl yet) is left alone: the setup wizard starts the first crawl.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

from apscheduler.triggers.cron import CronTrigger

LOOKBACK = timedelta(days=32)  # covers weekly and monthly schedules
_DOW = ["sun", "mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def cron_trigger(cron: str, tz: str) -> CronTrigger:
    """A trigger for a standard 5-field crontab line.

    APScheduler 3's `from_crontab` numbers weekdays from Monday = 0, unlike cron (Sunday = 0),
    so "0 2 * * 1" would fire on Tuesdays. Weekday numbers are turned into names first
    (steps such as */2 are left alone).
    """
    fields = cron.split()
    if len(fields) == 5:
        fields[4] = re.sub(r"(?<![/\d])\d+", lambda m: _DOW[int(m.group()) % 8], fields[4])
    return CronTrigger.from_crontab(" ".join(fields), timezone=tz)


def last_due(cron: str, tz: str, now: datetime) -> datetime | None:
    """The most recent time at or before `now` that the schedule fired."""
    trigger = cron_trigger(cron, tz)
    t = trigger.get_next_fire_time(None, now - LOOKBACK)
    prev = None
    while t is not None and t <= now:
        prev = t
        t = trigger.get_next_fire_time(prev, prev + timedelta(seconds=1))
    return prev


def missed(cron: str, tz: str, last_started: datetime | None, now: datetime) -> bool:
    if last_started is None:
        return False
    if last_started.tzinfo is None:
        last_started = last_started.replace(tzinfo=UTC)
    due = last_due(cron, tz, now)
    return due is not None and last_started < due
