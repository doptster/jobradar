"""Before the recruiter call: questions to ask (from what the post leaves out), a salary anchor
from your minimum and the market, and your notes. Rules in callprep.yaml; no LLM needed."""

from __future__ import annotations

import re
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from jobradar_core.fx import COUNTRY_CURRENCY, convert
from jobradar_core.models import FitScore, Job, WorkMode, urgency, utcnow
from pydantic import BaseModel, Field

_TEAM = re.compile(
    r"\bteams? of \d+|"
    r"\b\d+\s*\+?\s*(engineers|developers|people|reports|direct reports|headcount)\b",
    re.I,
)
_MODE = re.compile(r"\b(hybrid|remote|on[- ]?site|in[- ]office|work from home|wfh)\b", re.I)


class Question(BaseModel):
    id: str
    ask: str
    why: str


class SalaryAnchor(BaseModel):
    currency: str  # the job's own currency (SGD for SG)
    floor: float | None  # your minimum, in that currency
    band: tuple[float, float, float] | None  # p25, p50, p75 of the market (or the job's range)
    basis: str  # where the band comes from
    ask_low: float | None
    ask_high: float | None
    script: str  # what to say if asked about expectations


class CallPrep(BaseModel):
    questions: list[Question]
    anchor: SalaryAnchor
    notes: str = ""
    notes_updated: str | None = None
    focus: list[str] = Field(default_factory=list)  # 2-3 things to say about yourself


@lru_cache
def load_rules() -> dict[str, Any]:
    return dict(
        yaml.safe_load((Path(__file__).parent / "callprep.yaml").read_text(encoding="utf-8"))
    )


def _round(x: float, step: float = 500) -> float:
    return round(x / step) * step


def conditions(
    job: Job,
    fit: FitScore | None,
    recruiter: bool,
    needs_visa_for: list[str],
    now: datetime | None = None,
    usual_weeks: float | None = None,
) -> dict[str, Any]:
    role = (fit.role if fit else None) or {}
    jd_m, cv_m = float(role.get("jd_mgmt") or 0), float(role.get("resume_mgmt") or 0)
    wa = fit.work_auth if fit else None
    urg = urgency(job, now or utcnow(), usual_weeks)
    return {
        "recruiter": recruiter,
        "no_salary": job.salary is None,
        "needs_visa": job.country.value in needs_visa_for,
        "work_auth": bool(wa),
        "no_team_size": not _TEAM.search(job.description),
        "mgmt_gap": jd_m - cv_m >= 0.3,
        "mode_unknown": job.work_mode is WorkMode.UNKNOWN and not _MODE.search(job.description),
        "hard_to_fill": urg is not None,
        # placeholders
        "country": {"SG": "Singapore", "MY": "Malaysia"}.get(job.country.value, job.country.value),
        "work_auth_quote": (wa or {}).get("quote", "")[:140],
        "jd_mgmt": round(jd_m * 100),
        "cv_mgmt": round(cv_m * 100),
        "urgency": urg.label.lower() if urg else "",
    }


def salary_anchor(
    job: Job,
    floor_mine: float | None,
    my_currency: str,
    market_band: tuple[float, float, float] | None,
    fx: dict[str, float] | None = None,
) -> SalaryAnchor:
    """All inputs in your currency; the anchor is shown in the job's own currency."""
    cur = COUNTRY_CURRENCY.get(job.country, my_currency)

    def loc(x: float | None) -> float | None:
        try:
            return convert(x, my_currency, cur, fx) if x is not None else None
        except KeyError:
            return x

    band, basis = None, ""
    rng = job.salary or job.salary_estimate
    if rng and (rng.min or rng.max):
        lo, hi = rng.min or rng.max or 0, rng.max or rng.min or 0
        band = (lo, rng.p50 or (lo + hi) / 2, hi)
        basis = "the posted range" if job.salary else "JobRadar's estimate for this job"
    elif market_band:
        band, basis = (
            market_band,
            f"listed salaries for {job.level.value} roles in {job.country.value}",
        )
    f = loc(floor_mine)
    b = tuple(loc(x) or 0 for x in band) if band else None
    low: float | None
    high: float | None
    if b:
        low = max(b[1], f or 0)
        high = max(b[2], low * 1.15)
    elif f:
        low, high = f * 1.1, f * 1.3
        basis = "your minimum only (no market data for this role yet)"
    else:
        low = high = None
    low = _round(low) if low else None
    high = _round(high) if high else None
    if low and high:
        if not b:  # only your minimum to go on: get their number first
            script = (
                "Ask for their budget first; with no market data for this role, any number you "
                f"give may be too low. If pressed, say at least {cur} {low:,.0f} to {high:,.0f} "
                "a month."
            )
        else:
            script = (
                f"If they ask for your expectations, say {cur} {low:,.0f} to {high:,.0f} a month "
                "and let them make the first offer."
            )
        if f:
            script += f" Don't go below {cur} {_round(f):,.0f}, your minimum."
    else:
        script = "Set your minimum in Tuning to get a suggested range."
    return SalaryAnchor(
        currency=cur,
        floor=_round(f) if f else None,
        band=(b[0], b[1], b[2]) if b else None,
        basis=basis,
        ask_low=low,
        ask_high=high,
        script=script,
    )


def call_prep(
    job: Job,
    fit: FitScore | None,
    *,
    recruiter: bool,
    needs_visa_for: list[str],
    floor_mine: float | None,
    my_currency: str,
    market_band: tuple[float, float, float] | None = None,
    notes: str = "",
    notes_updated: str | None = None,
    usual_weeks: float | None = None,
) -> CallPrep:
    rules = load_rules()
    c = conditions(job, fit, recruiter, needs_visa_for, usual_weeks=usual_weeks)
    qs = [
        Question(id=q["id"], ask=q["ask"].format(**c), why=q["why"].format(**c))
        for q in rules["questions"]
        if c.get(q["when"])
    ] + [Question(id=q["id"], ask=q["ask"], why=q["why"]) for q in rules["always"]]
    # what to lead with: the job's demands your resume does show (from the role match)
    demands = ((fit.role if fit else None) or {}).get("demands", [])
    focus = [
        f"{d['label'].capitalize()}: “{d['resume_line']}”" for d in demands if d.get("resume_line")
    ][:3]
    return CallPrep(
        questions=qs,
        anchor=salary_anchor(job, floor_mine, my_currency, market_band),
        notes=notes,
        notes_updated=notes_updated,
        focus=focus,
    )
