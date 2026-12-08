"""RuleScorer: implements `jobradar_core.contracts.FitScorer`.

Transparent weighted rules, each component in [0, 1]:

  level     job level vs the levels you target (adjacent levels get partial credit)
  skills    share of the job's skills you have (your profile skills + nice_to_have)
  salary    effective salary (listed or estimated) vs your minimum
  location  country/city/remote match
  recency   newer postings score higher (decays to 0 over `stale_days`)

`must_have` keywords missing from the JD halve the total. Weights are configurable:
  modules: { fit_scorer: { impl: rule, weights: { skills: 0.4 } } }
"""

from __future__ import annotations

import re
from datetime import UTC, datetime

from jobradar_core.config import SearchPrefs
from jobradar_core.fx import COUNTRY_CURRENCY, convert
from jobradar_core.models import Country, FitScore, Job, Level, Profile, SalaryRange, WorkMode

DEFAULT_WEIGHTS = {
    "level": 0.25,
    "skills": 0.30,
    "experience": 0.10,
    "salary": 0.15,
    "location": 0.10,
    "recency": 0.10,
}

# "8+ years", "minimum of 5 years", "5-8 years of experience"
_YEARS = re.compile(
    r"(?:minimum (?:of )?|at least )?(\d{1,2})\s*(?:\+|-\s*\d{1,2})?\s*"
    r"(?:\+\s*)?years?(?:['’]s?)?(?: of)?(?: \w+){0,3} experience",
    re.I,
)


def required_years(text: str) -> int | None:
    """The years of experience a JD asks for (largest plausible mention), if any."""
    found = [int(m.group(1)) for m in _YEARS.finditer(text) if 1 <= int(m.group(1)) <= 20]
    return max(found) if found else None


_LADDER = [
    Level.JUNIOR,
    Level.MID,
    Level.SENIOR,
    Level.LEAD,
    Level.STAFF,
    Level.PRINCIPAL,
    Level.MANAGER,
    Level.SENIOR_MANAGER,
    Level.HEAD,
    Level.DIRECTOR,
    Level.VP,
    Level.CXO,
]


def _in_job_currency(sal: SalaryRange, country: Country, top: float) -> tuple[str, float]:
    """`top` (in your currency) as the job's country quotes it, e.g. SGD for an SG job.
    Uses the local figure saved with the salary, else converts; your currency if neither works."""
    local = sal.local_currency or COUNTRY_CURRENCY.get(country)
    if not local or local == sal.currency:
        return sal.currency, top
    shown = sal.local_max if sal.max else sal.local_min
    if shown is None:
        try:
            shown = convert(top, sal.currency, local)
        except KeyError:
            return sal.currency, top
    return local, shown or 0.0


class RuleScorer:
    name = "rule"
    version = "0.2.0"

    def __init__(
        self, weights: dict[str, float] | None = None, stale_days: int = 60, **_: object
    ) -> None:
        w = {**DEFAULT_WEIGHTS, **(weights or {})}
        total = sum(w.values()) or 1.0
        self.weights = {k: v / total for k, v in w.items()}
        self.stale_days = stale_days

    # -- components -------------------------------------------------------------------
    @staticmethod
    def level(prefs: SearchPrefs, job: Job) -> tuple[float, str | None]:
        if not prefs.levels:
            return 1.0, None
        if job.level is Level.UNKNOWN:
            return 0.5, "Seniority not stated"
        if job.level in prefs.levels:
            return 1.0, f"Level matches ({job.level.value})"
        if job.level in _LADDER:
            i = _LADDER.index(job.level)
            near = {_LADDER[j] for j in (i - 1, i + 1) if 0 <= j < len(_LADDER)}
            if near & set(prefs.levels):
                return 0.5, f"Adjacent level ({job.level.value})"
        return 0.0, f"Level {job.level.value} is outside your targets"

    @staticmethod
    def skills(profile: Profile, prefs: SearchPrefs, job: Job) -> tuple[float, str | None]:
        """Share of the job's skills your resume/profile covers (same basis as matched/gaps).

        Saturates at ~60% coverage: few people tick every box on a long JD skills list.
        """
        theirs = [s.lower() for s in job.skills]
        if not theirs:
            return 0.5, None
        mine = {s.lower() for s in [*profile.skills, *prefs.nice_to_have]}
        text = profile.resume_text.lower()
        if not mine and not text:
            return 0.5, "Add skills to your profile for a better match"
        hit = [s for s in theirs if s in mine or (text and s in text)]
        score = min(1.0, len(hit) / max(1.0, 0.6 * len(theirs)))
        if hit:
            return score, f"Skills: {len(hit)} of {len(theirs)} covered ({', '.join(hit[:4])})"
        return score, "None of the listed skills are in your resume"

    @staticmethod
    def salary(prefs: SearchPrefs, job: Job) -> tuple[float, str | None]:
        country = job.country.value
        floor = prefs.salary.floor(country)
        whose = f"your {country} minimum" if prefs.salary.country_floor(country) else "your minimum"
        sal = job.effective_salary(prefs.salary.include_estimated)
        if floor is None:
            return 1.0, None
        if sal is None or (sal.max is None and sal.min is None):
            return 0.5, "Salary not listed"
        top = sal.max or sal.min or 0
        est = " (estimated)" if sal.source == "estimated" else ""
        cur, shown = _in_job_currency(sal, job.country, top)
        if sal.derived_from:  # a rough guess from another market's pay: no penalty
            guess = f"{cur} {shown:,.0f}/mo, a rough estimate from {sal.derived_from} pay"
            if top >= floor:
                return 1.0, f"Pays up to {guess}"
            return 0.5, f"Salary not listed (up to {guess})"
        if top >= floor:
            return 1.0, f"Pays up to {cur} {shown:,.0f}/mo{est}"
        return max(0.0, top / floor), f"Below {whose}: {cur} {shown:,.0f}/mo{est}"

    @staticmethod
    def location(prefs: SearchPrefs, job: Job) -> tuple[float, str | None]:
        for r in prefs.regions:
            if r.country == job.country:
                if r.cities and job.city and job.city.lower() in {c.lower() for c in r.cities}:
                    return 1.0, f"In {job.city}"
                if job.work_mode is WorkMode.REMOTE and r.remote:
                    return 1.0, "Remote"
                return 0.8, None
        if job.work_mode is WorkMode.REMOTE and any(r.remote for r in prefs.regions):
            return 0.7, "Remote (outside your countries)"
        return 0.0, "Outside your regions"

    def recency(self, job: Job) -> tuple[float, str | None]:
        ts = job.posted_at or job.first_seen
        if ts is None:
            return 0.5, None
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=UTC)
        days = max(0.0, (datetime.now(UTC) - ts).total_seconds() / 86400)
        score = max(0.0, 1 - days / self.stale_days)
        return score, ("Posted this week" if days <= 7 else None)

    # -- total ------------------------------------------------------------------------
    @staticmethod
    def experience(profile: Profile, job: Job) -> tuple[float, str | None]:
        need = required_years(job.description)
        have = profile.years_experience
        if need is None or have is None:
            return 0.7, None
        if have >= need:
            return 1.0, f"Asks for {need}+ years; you have {have:.0f}"
        return max(0.0, have / need), f"Asks for {need}+ years; you have {have:.0f}"

    @staticmethod
    def coverage(profile: Profile, job: Job) -> tuple[list[str], list[str], list[str]]:
        """(matched, gaps, extra gaps) of the job's skills against your resume/profile."""
        mine = {s.lower() for s in profile.skills}
        text = profile.resume_text.lower()
        matched: list[str] = []
        gaps: list[str] = []
        for sk in job.skills:
            (matched if sk.lower() in mine or (text and sk.lower() in text) else gaps).append(sk)
        return matched, gaps, []

    def score(self, profile: Profile, prefs: SearchPrefs, job: Job) -> FitScore:
        parts = {
            "level": self.level(prefs, job),
            "skills": self.skills(profile, prefs, job),
            "experience": self.experience(profile, job),
            "salary": self.salary(prefs, job),
            "location": self.location(prefs, job),
            "recency": self.recency(job),
        }
        total = sum(self.weights.get(k, 0) * v for k, (v, _) in parts.items())
        reasons = [r for _, r in parts.values() if r]
        text = f"{job.title}\n{job.description}".lower()
        missing = [m for m in prefs.must_have if m.lower() not in text]
        if missing:
            total *= 0.5
            reasons.insert(0, "Missing must-haves: " + ", ".join(missing))
        matched, gaps, _ = self.coverage(profile, job)
        need, have = required_years(job.description), profile.years_experience
        if need is not None and have is not None and have < need:
            gaps = [f"{need}+ years of experience (you have {have:.0f})", *gaps]
        # round components so the score is stable across runs within the same day
        return FitScore(
            score=round(total * 100, 1),
            components={k: round(v, 3) for k, (v, _) in parts.items()},
            reasons=reasons,
            impl=f"{self.name}@{self.version}",
            matched=matched,
            gaps=[*(f"Must-have: {m}" for m in missing), *gaps],
        )
