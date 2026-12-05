"""Coverage: where your jobs come from, and what each source alone would have missed.

The key number is "only here": jobs found by exactly one source. For job-alert emails
(LinkedIn, JobStreet) it measures what the crawl misses on those sites.
"""

from __future__ import annotations

from collections import Counter, defaultdict

from jobradar_core.models import Job
from pydantic import BaseModel, Field

LABELS: dict[str, str] = {
    "mycareersfuture": "MyCareersFuture (SG government board)",
    "greenhouse": "Company boards: Greenhouse",
    "lever": "Company boards: Lever",
    "ashby": "Company boards: Ashby",
    "smartrecruiters": "Company boards: SmartRecruiters",
    "email_alerts": "Job-alert emails (LinkedIn, JobStreet, Indeed, NodeFlair, ...)",
    "workday": "Company boards: Workday",
    "successfactors": "Company boards: SuccessFactors",
    "remote_boards": "Remote job boards (Remotive, We Work Remotely)",
    "manual": "Added by you",
    "web_search": "Web search of career pages",
    "linkedin": "LinkedIn (scraper, opt-in)",
    "indeed": "Indeed (scraper, opt-in)",
}


class SourceCoverage(BaseModel):
    source: str
    label: str
    jobs: int  # active jobs this source found
    only_here: int  # ... that no other source found
    by_country: dict[str, int] = Field(default_factory=dict)
    companies: int = 0


class Coverage(BaseModel):
    total: int  # active jobs
    multi_source: int  # found by 2+ sources
    sources: list[SourceCoverage]
    by_country: dict[str, int]
    companies_by_country: dict[str, int]
    # share of jobs from job-alert emails that the crawl did NOT find; None without alerts
    alerts_missed_by_crawl: float | None = None


def _kind(ref: str) -> str:
    return ref.split(":", 1)[0]


def coverage(jobs: list[Job]) -> Coverage:
    active = [j for j in jobs if j.active]
    per: dict[str, list[Job]] = defaultdict(list)
    only: Counter[str] = Counter()
    for j in active:
        kinds = {_kind(s) for s in j.sources} or {"unknown"}
        for k in kinds:
            per[k].append(j)
        if len(kinds) == 1:
            only[next(iter(kinds))] += 1
    rows = [
        SourceCoverage(
            source=k,
            label=LABELS.get(k, k),
            jobs=len(js),
            only_here=only[k],
            by_country=dict(Counter(j.country.value for j in js)),
            companies=len({j.company for j in js}),
        )
        for k, js in per.items()
    ]
    rows.sort(key=lambda r: -r.jobs)
    alerts = per.get("email_alerts", [])
    return Coverage(
        total=len(active),
        multi_source=sum(1 for j in active if len({_kind(s) for s in j.sources}) > 1),
        sources=rows,
        by_country=dict(Counter(j.country.value for j in active)),
        companies_by_country={
            c: len({j.company for j in active if j.country.value == c})
            for c in {j.country.value for j in active}
        },
        alerts_missed_by_crawl=round(only["email_alerts"] / len(alerts), 3) if alerts else None,
    )
