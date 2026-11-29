"""Market supply/demand from the jobs JobRadar has seen. Pure functions over Job lists."""

from __future__ import annotations

import statistics
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta

from jobradar_core.models import Job
from pydantic import BaseModel


class WeekCount(BaseModel):
    week: str  # ISO week start, YYYY-MM-DD (Monday)
    counts: dict[str, int]


class SkillTrend(BaseModel):
    skill: str
    recent: int  # postings in the last `window` days
    previous: int  # postings in the window before
    change: float  # relative change, recent vs previous (inf-safe)


class SalaryBand(BaseModel):
    key: str  # e.g. "SG · staff"
    n: int
    p25: float
    p50: float
    p75: float
    currency: str


class CompanyVelocity(BaseModel):
    company: str
    new_postings: int
    active: int


class MarketReport(BaseModel):
    total_active: int
    by_country: dict[str, int]
    by_level: dict[str, int]
    by_track: dict[str, int]
    weekly: list[WeekCount]
    skills: list[SkillTrend]
    salary_bands: list[SalaryBand]
    companies: list[CompanyVelocity]


def _week(ts: datetime) -> str:
    d = ts.date() - timedelta(days=ts.weekday())
    return d.isoformat()


def _seen(j: Job) -> datetime:
    ts = j.posted_at or j.first_seen
    return ts if ts.tzinfo else ts.replace(tzinfo=UTC)


def market_report(
    jobs: list[Job], now: datetime | None = None, weeks: int = 12, window: int = 28, top: int = 15
) -> MarketReport:
    now = now or datetime.now(UTC)
    active = [j for j in jobs if j.active]
    start = now - timedelta(weeks=weeks)

    weekly: dict[str, Counter[str]] = defaultdict(Counter)
    for j in jobs:
        ts = _seen(j)
        if ts >= start:
            weekly[_week(ts)][j.country.value] += 1

    recent_cut, prev_cut = now - timedelta(days=window), now - timedelta(days=2 * window)
    recent: Counter[str] = Counter()
    previous: Counter[str] = Counter()
    for j in jobs:
        ts = _seen(j)
        bucket = recent if ts >= recent_cut else previous if ts >= prev_cut else None
        if bucket is not None:
            bucket.update(set(j.skills))
    skills = [
        SkillTrend(
            skill=s,
            recent=n,
            previous=previous[s],
            change=round((n - previous[s]) / max(previous[s], 1), 2),
        )
        for s, n in recent.most_common(top)
    ]

    groups: dict[tuple[str, str], list[float]] = defaultdict(list)
    currency = "MYR"
    for j in active:
        if j.salary and j.salary.source == "listed":
            s = j.salary.monthly()
            vals = [v for v in (s.min, s.max) if v]
            if vals:
                currency = s.currency
                groups[(j.country.value, j.level.value)].append(sum(vals) / len(vals))
    bands = []
    for (country, level), vals in sorted(groups.items()):
        if len(vals) >= 5:
            q = statistics.quantiles(sorted(vals), n=4, method="inclusive")
            bands.append(
                SalaryBand(
                    key=f"{country} · {level}",
                    n=len(vals),
                    p25=round(q[0]),
                    p50=round(q[1]),
                    p75=round(q[2]),
                    currency=currency,
                )
            )

    new_by_co = Counter(j.company for j in jobs if _seen(j) >= recent_cut)
    active_by_co = Counter(j.company for j in active)
    companies = [
        CompanyVelocity(company=c, new_postings=n, active=active_by_co[c])
        for c, n in new_by_co.most_common(top)
    ]

    return MarketReport(
        total_active=len(active),
        by_country=dict(Counter(j.country.value for j in active)),
        by_level=dict(Counter(j.level.value for j in active).most_common()),
        by_track=dict(Counter(j.track.value for j in active)),
        weekly=[WeekCount(week=w, counts=dict(c)) for w, c in sorted(weekly.items())],
        skills=skills,
        salary_bands=bands,
        companies=companies,
    )
