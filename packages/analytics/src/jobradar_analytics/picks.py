"""Top picks: the few jobs worth applying to now. Rules are explicit and explainable."""

from __future__ import annotations

from datetime import UTC, datetime

from jobradar_core.config import SearchPrefs
from jobradar_core.models import FitScore, Job
from pydantic import BaseModel


class Pick(BaseModel):
    fingerprint: str
    why: str  # one line


def _age_days(job: Job, now: datetime) -> float:
    ts = job.posted_at or job.first_seen
    ts = ts if ts.tzinfo else ts.replace(tzinfo=UTC)
    return (now - ts).total_seconds() / 86400


def top_picks(
    scored: list[tuple[Job, FitScore | None]],
    prefs: SearchPrefs,
    tracked: set[str],
    now: datetime | None = None,
) -> list[Pick]:
    """Jobs that clear every bar, best first. Never relaxes the bar to fill the list."""
    now = now or datetime.now(UTC)
    rules = prefs.top_picks
    out: list[tuple[float, Pick]] = []
    for job, fit in scored:
        if fit is None or fit.hidden or fit.score < rules.min_fit or job.fingerprint in tracked:
            continue
        if prefs.levels and job.level not in prefs.levels:
            continue
        age = _age_days(job, now)
        if age > rules.max_age_days:
            continue
        sal = job.effective_salary(prefs.salary.include_estimated)
        if sal and sal.derived_from:
            sal = None  # a rough guess from another market: pay unknown, not below your floor
        top = (sal.max or sal.min) if sal else None
        floor = prefs.salary.floor(job.country.value)
        if floor and top is not None and top < floor:
            continue
        if floor and top is None and rules.require_salary:
            continue  # pay unknown: can't tell if it clears your minimum
        bits = [f"fit {round(fit.score)}", f"{job.level.value} level"]
        if fit.chance is not None:
            bits.append(f"~{round(fit.chance * 100)}% interview chance")
        if top is not None and floor:
            bits.append(
                "pay clears your floor" + (" (est.)" if sal and sal.source == "estimated" else "")
            )
        bits.append("posted today" if age < 1 else f"posted {int(age)}d ago")
        rank = fit.score + (fit.chance or 0) * 20 - age * 0.3
        out.append((rank, Pick(fingerprint=job.fingerprint, why=" · ".join(bits))))
    out.sort(key=lambda x: -x[0])
    # never more than 3: a short list gets acted on
    return [p for _, p in out[: min(rules.limit, 3)]]
