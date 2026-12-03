"""Company pages: everything JobRadar knows about one employer, from the jobs it has stored.

- its open jobs, how many closed, and new postings per week
- visa signals across its jobs ("no sponsorship" on 2 of 9)
- whether you watch its board
- recruiter posts that *may* be this company. Recruiters often hide the client ("an
  award-winning InsurTech headquartered in Singapore"). These are guesses, ranked by wording
  similarity to the company's own jobs, shared domains and country, with the reasons shown.
  They're only listed above a minimum similarity.
"""

from __future__ import annotations

import math
from collections import Counter
from datetime import UTC, datetime, timedelta

from jobradar_career_match import domains_in, fit_idf
from jobradar_career_match.role import tokens
from jobradar_core.models import FitScore, Job, company_key, open_since, urgency, usual_open_weeks
from pydantic import BaseModel

from .manual import is_recruiter

COUNTRY_NAMES = {"SG": "singapore", "MY": "malaysia"}
WEEKS = 12
MIN_SIMILARITY = 0.12  # wording similarity below this is noise
MARGIN = 1.15  # a guess must read this much more like this company than the next closest
MIN_JOBS = 2  # companies with fewer stored job posts are too thin to compare against


class Week(BaseModel):
    week: str  # Monday, YYYY-MM-DD
    new: int


class VisaSignal(BaseModel):
    label: str
    jobs: int
    quote: str


class RecruiterGuess(BaseModel):
    fingerprint: str
    title: str
    company: str  # the recruiter / "client not named"
    score: float  # 0-1
    reasons: list[str]


class CompanyView(BaseModel):
    key: str
    name: str
    countries: list[str]
    open_jobs: list[str]  # fingerprints, best fit first
    closed: int
    weekly: list[Week]
    visa: list[VisaSignal]
    visa_of: int  # open jobs the visa signals were read from
    hard_to_fill: int = 0  # open jobs reposted 2+ times or open 6+ weeks
    domains: list[str]
    watched: bool
    recruiter_posts: list[RecruiterGuess]


def _aware(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def _monday(t: datetime) -> str:
    d = _aware(t).date()
    return (d - timedelta(days=d.weekday())).isoformat()


def company_view(
    key: str,
    jobs: list[Job],
    fits: dict[str, FitScore],
    watched: set[str],
    now: datetime,
) -> CompanyView | None:
    """`jobs`: every stored job (active or not), so closed ones and recruiter posts count."""
    mine = [j for j in jobs if company_key(j.company) == key]
    if not mine:
        return None
    open_ = [j for j in mine if j.active]
    name = Counter(j.company for j in (open_ or mine)).most_common(1)[0][0]
    # weekly new postings, oldest first, with empty weeks shown
    start = _aware(now) - timedelta(weeks=WEEKS - 1)
    counts = Counter(_monday(j.first_seen) for j in mine if _aware(j.first_seen) >= start)
    weekly = [
        Week(week=w, new=counts.get(w, 0))
        for w in (_monday(start + timedelta(weeks=i)) for i in range(WEEKS))
    ]
    # visa / work-auth limits the JDs state
    visa: dict[str, VisaSignal] = {}
    for j in open_:
        wa = (fits.get(j.fingerprint) or FitScore(score=0, impl="")).work_auth
        if wa:
            label = wa.get("label", wa.get("flag", "limit"))
            if label in visa:
                visa[label].jobs += 1
            else:
                visa[label] = VisaSignal(label=label, jobs=1, quote=wa.get("quote", ""))
    domains = core_domains(open_ or mine)
    active = [j for j in jobs if j.active]
    usual = usual_open_weeks([(company_key(j.company), open_since(j)) for j in active], now)
    countries = sorted({j.country.value for j in mine})
    best = sorted(
        open_, key=lambda j: -(fits[j.fingerprint].score if j.fingerprint in fits else -1)
    )
    return CompanyView(
        key=key,
        name=name,
        countries=countries,
        open_jobs=[j.fingerprint for j in best],
        closed=len(mine) - len(open_),
        weekly=weekly,
        visa=sorted(visa.values(), key=lambda v: -v.jobs),
        visa_of=len(open_),
        hard_to_fill=sum(urgency(j, now, usual.get(key, usual[""])) is not None for j in open_),
        domains=domains,
        watched=key in watched,
        recruiter_posts=recruiter_guesses(mine, domains, countries, jobs),
    )


def core_domains(jobs: list[Job]) -> list[str]:
    """Domains named in at least 30% of the company's own job posts (min. 1)."""
    per = Counter(d for j in jobs for d in set(domains_in(j.description, 2)))
    need = max(1, round(len(jobs) * 0.3))
    return [d for d, n in per.most_common() if n >= need][:4]


def _vec(text: str, idf: dict[str, float]) -> dict[str, float]:
    v: Counter[str] = Counter(tokens(text))
    w = {t: c * idf.get(t, 1.0) for t, c in v.items()}
    norm = math.sqrt(sum(x * x for x in w.values())) or 1.0
    return {t: x / norm for t, x in w.items()}


def _dot(a: dict[str, float], b: dict[str, float]) -> float:
    if len(a) > len(b):
        a, b = b, a
    return sum(x * b.get(t, 0.0) for t, x in a.items())


def recruiter_guesses(
    mine: list[Job], domains: list[str], countries: list[str], jobs: list[Job]
) -> list[RecruiterGuess]:
    """Recruiter posts that read more like this company's posts than any other company's."""
    key = company_key(mine[0].company)
    posts = [j for j in jobs if j.active and is_recruiter(j) and j.description]
    groups: dict[str, list[str]] = {}
    for j in jobs:
        if j.active and j.description and not is_recruiter(j):
            groups.setdefault(company_key(j.company), []).append(j.description)
    groups = {k: v for k, v in groups.items() if len(v) >= MIN_JOBS}
    if not posts or key not in groups or len(groups) < 2:
        return []
    texts = {k: "\n".join(v) for k, v in groups.items()}
    idf = fit_idf(list(texts.values()) + [p.description for p in posts])
    vecs = {k: _vec(t, idf) for k, t in texts.items()}
    out = []
    for p in posts:
        if company_key(p.company) == key:
            continue
        pv = _vec(p.description, idf)
        ranked = sorted(((_dot(pv, v), k) for k, v in vecs.items()), reverse=True)
        (sim, best), (runner, _) = ranked[0], ranked[1]
        if best != key or sim < MIN_SIMILARITY or sim < runner * MARGIN:
            continue
        reasons = [
            f"reads most like its job posts ({sim:.0%} similar; next closest company {runner:.0%})"
        ]
        shared = sorted(set(domains_in(p.description, 1)) & set(domains))
        if shared:
            reasons.append(f"same domain: {', '.join(d.replace('_', ' ') for d in shared)}")
        same_country = p.country.value in countries
        if same_country:
            reasons.append(f"hiring in {p.country.value}, like this company")
        low = p.description.lower()
        hq = next(
            (c for c in countries if f"headquartered in {COUNTRY_NAMES.get(c, '?')}" in low), None
        )
        if hq:
            reasons.append(f"says the client is headquartered in {COUNTRY_NAMES[hq].title()}")
        score = 0.4 * min(1.0, (sim / runner - 1) / 0.5) + 0.3 * bool(shared)
        score += 0.15 * same_country + 0.15 * bool(hq)
        out.append(
            RecruiterGuess(
                fingerprint=p.fingerprint,
                title=p.title,
                company=p.company,
                score=round(score, 2),
                reasons=reasons,
            )
        )
    return sorted(out, key=lambda g: -g.score)[:5]
