"""Your own search: funnel, response rates by segment, time to response, stale apps."""

from __future__ import annotations

import statistics
from collections import defaultdict
from datetime import UTC, datetime

from jobradar_core.models import Application, ApplicationStatus, Job
from pydantic import BaseModel

S = ApplicationStatus
SUBMITTED = {S.APPLIED, S.SCREENING, S.INTERVIEWING, S.OFFER, S.ACCEPTED, S.REJECTED, S.GHOSTED}
RESPONDED = {S.SCREENING, S.INTERVIEWING, S.OFFER, S.ACCEPTED}
FUNNEL = [S.SAVED, S.APPLIED, S.SCREENING, S.INTERVIEWING, S.OFFER, S.ACCEPTED]


class Segment(BaseModel):
    key: str
    applied: int
    responded: int
    rate: float


class StaleApp(BaseModel):
    application_id: str
    title: str
    company: str
    days_since_applied: int


class PersonalReport(BaseModel):
    funnel: dict[str, int]  # how many applications ever reached each stage
    response_rate: float | None
    by_level: list[Segment]
    by_track: list[Segment]
    by_source: list[Segment]
    median_days_to_response: float | None
    stale: list[StaleApp]


def _reached(app: Application) -> set[ApplicationStatus]:
    return {t.to_status for t in app.history} | {app.status}


def _applied_at(app: Application) -> datetime | None:
    for t in app.history:
        if t.to_status in SUBMITTED:
            return t.at if t.at.tzinfo else t.at.replace(tzinfo=UTC)
    return None


def _segments(rows: list[tuple[str, bool]]) -> list[Segment]:
    agg: dict[str, list[bool]] = defaultdict(list)
    for key, ok in rows:
        agg[key].append(ok)
    return sorted(
        (
            Segment(key=k, applied=len(v), responded=sum(v), rate=round(sum(v) / len(v), 3))
            for k, v in agg.items()
        ),
        key=lambda s: -s.applied,
    )


def personal_report(
    apps: list[Application], jobs: dict[str, Job], now: datetime | None = None, stale_days: int = 21
) -> PersonalReport:
    now = now or datetime.now(UTC)
    funnel = {s.value: 0 for s in FUNNEL}
    for a in apps:
        reached = _reached(a)
        for i, stage in enumerate(FUNNEL):
            # reaching a later stage implies the earlier ones
            if any(s in reached for s in FUNNEL[i:]) or (
                stage is S.APPLIED and reached & SUBMITTED
            ):
                funnel[stage.value] += 1
    submitted = [a for a in apps if _reached(a) & SUBMITTED]
    rows_level, rows_track, rows_src, delays, stale = [], [], [], [], []
    for a in submitted:
        ok = bool(_reached(a) & RESPONDED)
        job = jobs.get(a.job_fingerprint)
        if job:
            rows_level.append((job.level.value, ok))
            rows_track.append((job.track.value, ok))
            rows_src.append((job.sources[0].split(":")[0] if job.sources else "unknown", ok))
        applied = _applied_at(a)
        if applied and ok:
            first = next((t.at for t in a.history if t.to_status in RESPONDED), None)
            if first:
                first = first if first.tzinfo else first.replace(tzinfo=UTC)
                delays.append((first - applied).total_seconds() / 86400)
        if applied and a.status is S.APPLIED and (now - applied).days >= stale_days:
            stale.append(
                StaleApp(
                    application_id=a.id,
                    title=job.title if job else "?",
                    company=job.company if job else "?",
                    days_since_applied=(now - applied).days,
                )
            )
    responded = sum(1 for a in submitted if _reached(a) & RESPONDED)
    return PersonalReport(
        funnel=funnel,
        response_rate=round(responded / len(submitted), 3) if submitted else None,
        by_level=_segments(rows_level),
        by_track=_segments(rows_track),
        by_source=_segments(rows_src),
        median_days_to_response=round(statistics.median(delays), 1) if delays else None,
        stale=sorted(stale, key=lambda x: -x.days_since_applied),
    )
