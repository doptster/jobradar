"""FingerprintDeduper: implements `jobradar_core.contracts.Deduper`.

1. Exact: same `Job.fingerprint` (company key + title + country + city).
2. Near-duplicate: same company key + country and title token-Jaccard >= threshold
   (e.g. "Staff Engineer, Payments" vs "Staff Engineer - Payments").
Merging keeps the richest data: union of sources, listed salary, longest description.
"""

from __future__ import annotations

import re

from jobradar_core.models import Job, company_key

_TOK = re.compile(r"[a-z0-9]+")


def _tokens(s: str) -> set[str]:
    return set(_TOK.findall(s.lower()))


def jaccard(a: str, b: str) -> float:
    ta, tb = _tokens(a), _tokens(b)
    return len(ta & tb) / len(ta | tb) if ta and tb else 0.0


def merge(base: Job, other: Job) -> Job:
    """`base` keeps its identity (title/company/location => fingerprint)."""
    # show the brand ("Grab"), not the legal entity ("Grabtaxi Holdings Pte. Ltd."); both
    # share a company_key, so the fingerprint doesn't change
    brand = min(base.company, other.company, key=len)
    return base.model_copy(
        update={
            "company": brand if company_key(brand) == company_key(base.company) else base.company,
            "sources": list(dict.fromkeys([*base.sources, *other.sources])),
            "salary": base.salary or other.salary,
            "description": max(base.description, other.description, key=len),
            "skills": list(dict.fromkeys([*base.skills, *other.skills])),
            "posted_at": min(filter(None, [base.posted_at, other.posted_at]), default=None),
            "employment_type": base.employment_type or other.employment_type,
        }
    )


class FingerprintDeduper:
    name = "fingerprint"
    version = "0.1.0"

    def __init__(self, title_threshold: float = 0.85, **_: object) -> None:
        self.threshold = title_threshold

    def dedupe(self, incoming: list[Job], existing: dict[str, Job]) -> list[Job]:
        out: dict[str, Job] = {}
        # bucket by (company, country) for near-dup comparisons
        buckets: dict[tuple[str, str], list[str]] = {}
        for job in incoming:
            fp = job.fingerprint
            if fp not in out:
                key = (company_key(job.company), job.country.value)
                twin = next(
                    (
                        f
                        for f in buckets.get(key, [])
                        if jaccard(out[f].title, job.title) >= self.threshold
                    ),
                    None,
                )
                if twin is not None:
                    out[twin] = merge(out[twin], job)
                    continue
                buckets.setdefault(key, []).append(fp)
                out[fp] = job
            else:
                out[fp] = merge(out[fp], job)
        # carry over sources already known for stored jobs
        for fp, job in out.items():
            if fp in existing:
                prev = existing[fp]
                out[fp] = job.model_copy(
                    update={
                        "sources": list(dict.fromkeys([*job.sources, *prev.sources])),
                        "salary": job.salary or prev.salary,
                    }
                )
        return list(out.values())
