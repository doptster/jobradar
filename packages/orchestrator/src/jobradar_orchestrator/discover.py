"""Find more of what you like, from the jobs you saved or applied to.

- **Similar companies:** companies whose jobs are in JobRadar but that you don't watch,
  ranked by how much their posts read like the ones you liked (TF-IDF), shared domains
  (payments, crypto, ...) and shared countries. Each comes with its reasons.
- **Titles to add:** titles of jobs you liked that your search titles (and the titles
  JobRadar expands them to) don't cover. Seen at least twice before they're suggested.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict

from jobradar_career_match import domains_in, fit_idf, load_rules
from jobradar_core.models import Job, company_key
from pydantic import BaseModel

from .companies import _dot, _vec
from .manual import is_recruiter

MIN_TITLE_COUNT = 2
MIN_SCORE = 0.3


class SimilarCompany(BaseModel):
    key: str
    name: str
    score: float  # 0-1
    reasons: list[str]
    open_jobs: int
    countries: list[str]


class TitleSuggestion(BaseModel):
    title: str
    count: int  # jobs you liked with this title
    companies: list[str]


def _label(d: str) -> str:
    return str(load_rules()["domains"].get(d, {}).get("label") or d.replace("_", " "))


def similar_companies(
    liked: list[Job], jobs: list[Job], watched: set[str], limit: int = 10
) -> list[SimilarCompany]:
    seeds = [j for j in liked if j.description]
    if not seeds:
        return []
    seed_keys = {company_key(j.company) for j in liked}
    groups: dict[str, list[Job]] = defaultdict(list)
    for j in jobs:
        k = company_key(j.company)
        if j.active and j.description and not is_recruiter(j) and k not in seed_keys | watched:
            groups[k].append(j)
    if not groups:
        return []
    idf = fit_idf(
        [j.description for g in groups.values() for j in g] + [j.description for j in seeds]
    )
    seed_vecs = [(j, _vec(j.description, idf)) for j in seeds]
    seed_domains = Counter(d for j in seeds for d in domains_in(j.description, 2))
    seed_countries = {j.country.value for j in liked}
    doms_of = {k: {d for j in g for d in domains_in(j.description, 2)} for k, g in groups.items()}
    # a field most companies share (e.g. "data") says little; a rare one says a lot
    spread = Counter(d for ds in doms_of.values() for d in ds)
    best: dict[str, tuple[float, Job, Job]] = {}
    for k, g in groups.items():
        for j in g:
            v = _vec(j.description, idf)
            for sj, sv in seed_vecs:
                sim = _dot(v, sv)
                if k not in best or sim > best[k][0]:
                    best[k] = (sim, j, sj)
    top = max(b[0] for b in best.values()) or 1.0
    out = []
    for k, g in groups.items():
        sim, cj, sj = best[k]
        shared = sorted(doms_of[k] & set(seed_domains), key=lambda d: spread[d])
        dom = min(1.0, sum(1 - (spread[d] - 1) / len(groups) for d in shared))
        countries = sorted({j.country.value for j in g})
        same = [c for c in countries if c in seed_countries]
        score = 0.65 * sim / top + 0.25 * dom + 0.1 * bool(same)
        if score < MIN_SCORE:
            continue
        reasons = [f"its “{cj.title}” reads like “{sj.title}”, which you saved ({sim:.0%} alike)"]
        if shared:
            reasons.append("same field: " + ", ".join(_label(d) for d in shared[:2]))
        if same:
            reasons.append(f"hiring in {', '.join(same)}")
        out.append(
            SimilarCompany(
                key=k,
                name=g[0].company,
                score=round(score, 2),
                reasons=reasons,
                open_jobs=len(g),
                countries=countries,
            )
        )
    return sorted(out, key=lambda c: (-c.score, -c.open_jobs))[:limit]


_TAIL = re.compile(r"\s*(\(.*?\)|\[.*?\]|[,|\u2013\u2014-]\s.*|\s/\s.*)$")


def base_title(title: str) -> str:
    """'Staff Software Engineer, Payments (Remote)' -> 'Staff Software Engineer'."""
    t = re.sub(r"\s+", " ", title).strip()
    for _ in range(3):
        t2 = _TAIL.sub("", t).strip()
        if not t2 or t2 == t:
            break
        t = t2
    return t


def learned_titles(liked: list[Job], covered: list[str]) -> list[TitleSuggestion]:
    have = {c.lower() for c in covered}
    seen: dict[str, list[Job]] = defaultdict(list)
    names: dict[str, Counter[str]] = defaultdict(Counter)
    for j in liked:
        b = base_title(j.title)
        if len(b) < 4 or b.lower() in have:
            continue
        seen[b.lower()].append(j)
        names[b.lower()][b] += 1
    out = [
        TitleSuggestion(
            title=names[k].most_common(1)[0][0],
            count=len(js),
            companies=sorted({j.company for j in js})[:3],
        )
        for k, js in seen.items()
        if len(js) >= MIN_TITLE_COUNT
    ]
    return sorted(out, key=lambda t: (-t.count, t.title))
