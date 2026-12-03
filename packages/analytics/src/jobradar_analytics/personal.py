"""Your own search: funnel, response rates by segment, time to response, stale apps."""

from __future__ import annotations

import statistics
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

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


class Group(BaseModel):
    key: str
    applied: int
    replied: int  # any response: screening or further
    interviewed: int
    reply_rate: float
    interview_rate: float


class Dimension(BaseModel):
    """One way of splitting your applications, e.g. tailored resume vs not."""

    key: str
    label: str
    groups: list[Group]
    comparable: bool  # at least two known groups, each with >= MIN_GROUP applications
    note: str


MIN_GROUP = 5
INTERVIEWED = {S.INTERVIEWING, S.OFFER, S.ACCEPTED}
UNKNOWN = "unknown (applied before JobRadar kept track)"
DIMENSIONS: list[tuple[str, str]] = [
    ("tailored", "Tailored resume for the job"),
    ("cover_letter", "Cover letter"),
    ("resume", "Resume version"),
    ("level", "Level"),
    ("title_family", "Kind of title"),
    ("specialty", "Specialty"),
    ("source", "Where you found it"),
]


BOOL_LABELS = {
    "tailored": ("Tailored", "Not tailored"),
    "cover_letter": ("With a letter", "No letter"),
}


def _value(key: str, snap: dict[str, Any] | None) -> str:
    if snap is None:
        return UNKNOWN
    v = snap.get(key)
    if isinstance(v, bool):
        yes, no = BOOL_LABELS[key]
        return yes if v else no
    return str(v) if v else "not known"


def what_gets_replies(
    apps: list[Application], applied_with: dict[str, dict[str, Any]]
) -> list[Dimension]:
    """Reply and interview rates per group. Groups are only compared with >= MIN_GROUP each."""
    submitted = [a for a in apps if _reached(a) & SUBMITTED]
    out: list[Dimension] = []
    for key, label in DIMENSIONS:
        agg: dict[str, list[tuple[bool, bool]]] = defaultdict(list)
        for a in submitted:
            r = _reached(a)
            agg[_value(key, applied_with.get(a.id))].append(
                (bool(r & RESPONDED), bool(r & INTERVIEWED))
            )
        groups = sorted(
            (
                Group(
                    key=k,
                    applied=len(v),
                    replied=sum(x for x, _ in v),
                    interviewed=sum(y for _, y in v),
                    reply_rate=round(sum(x for x, _ in v) / len(v), 3),
                    interview_rate=round(sum(y for _, y in v) / len(v), 3),
                )
                for k, v in agg.items()
            ),
            key=lambda g: (g.key == UNKNOWN, -g.applied),
        )
        known = [g for g in groups if g.key not in (UNKNOWN, "not known")]
        big = [g for g in known if g.applied >= MIN_GROUP]
        comparable = len(big) >= 2
        if comparable:
            best = max(big, key=lambda g: g.reply_rate)
            note = f"Best reply rate: {best.key} ({best.reply_rate:.0%} of {best.applied})."
        elif len(known) < 2:
            note = "Only one group so far."
        else:
            note = f"Too few to compare yet: each group needs {MIN_GROUP}+ applications."
        out.append(Dimension(key=key, label=label, groups=groups, comparable=comparable, note=note))
    return out


class PersonalReport(BaseModel):
    funnel: dict[str, int]  # how many applications ever reached each stage
    response_rate: float | None
    by_level: list[Segment]
    by_track: list[Segment]
    by_source: list[Segment]
    median_days_to_response: float | None
    stale: list[StaleApp]
    what_gets_replies: list[Dimension] = []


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
    apps: list[Application],
    jobs: dict[str, Job],
    now: datetime | None = None,
    stale_days: int = 21,
    applied_with: dict[str, dict[str, Any]] | None = None,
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
        what_gets_replies=what_gets_replies(apps, applied_with or {}),
    )
