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

from datetime import UTC, datetime

from jobradar_core.config import SearchPrefs
from jobradar_core.models import FitScore, Job, Level, Profile, WorkMode

DEFAULT_WEIGHTS = {"level": 0.30, "skills": 0.30, "salary": 0.20, "location": 0.10, "recency": 0.10}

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


class RuleScorer:
    name = "rule"
    version = "0.1.0"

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
        mine = {s.lower() for s in [*profile.skills, *prefs.nice_to_have]}
        theirs = [s.lower() for s in job.skills]
        if not theirs:
            return 0.5, None
        if not mine:
            return 0.5, "Add skills to your profile for a better match"
        hit = [s for s in theirs if s in mine]
        score = min(1.0, len(hit) / min(len(theirs), 6))
        if hit:
            return score, "Skills: " + ", ".join(hit[:5])
        return score, "None of the listed skills are in your profile"

    @staticmethod
    def salary(prefs: SearchPrefs, job: Job) -> tuple[float, str | None]:
        floor = prefs.salary.min_monthly
        sal = job.effective_salary(prefs.salary.include_estimated)
        if floor is None:
            return 1.0, None
        if sal is None or (sal.max is None and sal.min is None):
            return 0.5, "Salary not listed"
        top = sal.max or sal.min or 0
        est = " (estimated)" if sal.source == "estimated" else ""
        if top >= floor:
            return 1.0, f"Pays up to {sal.currency} {top:,.0f}/mo{est}"
        return max(0.0, top / floor), f"Below your minimum: {sal.currency} {top:,.0f}/mo{est}"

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
    def score(self, profile: Profile, prefs: SearchPrefs, job: Job) -> FitScore:
        parts = {
            "level": self.level(prefs, job),
            "skills": self.skills(profile, prefs, job),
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
        # round components so the score is stable across runs within the same day
        return FitScore(
            score=round(total * 100, 1),
            components={k: round(v, 3) for k, (v, _) in parts.items()},
            reasons=reasons,
            impl=f"{self.name}@{self.version}",
        )
