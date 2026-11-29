"""MyCareersFuture (SG): public JSON API with mandatory salary ranges for most postings —
the best free source of labelled salaries for the salary estimator."""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
from jobradar_core.models import Country, RawJob, SalaryPeriod, SearchQuery

log = logging.getLogger(__name__)
API = "https://api.mycareersfuture.gov.sg/v2/jobs"
USER_AGENT = "JobRadar/0.1 (+https://github.com/doptster/jobradar; personal job search)"


class MyCareersFutureSource:
    name = "mycareersfuture"
    version = "0.1.0"
    supports_query = True

    def __init__(
        self,
        page_size: int = 100,
        max_pages: int = 3,
        min_interval: float = 0.5,
        client: httpx.Client | None = None,
        **_: object,
    ) -> None:
        self.page_size, self.max_pages, self.min_interval = page_size, max_pages, min_interval
        self.c = client or httpx.Client(timeout=30, headers={"User-Agent": USER_AGENT})

    def _page(self, q: str, page: int) -> dict[str, Any]:
        for attempt in range(4):
            r = self.c.get(API, params={"search": q, "limit": self.page_size, "page": page})
            if r.status_code in (429, 502, 503, 504) and attempt < 3:
                time.sleep(2**attempt)
                continue
            r.raise_for_status()
            data: dict[str, Any] = r.json()
            return data
        raise RuntimeError("unreachable")

    def search(self, query: SearchQuery) -> Iterator[RawJob]:
        if query.country is not Country.SG:
            return  # SG-only board
        cutoff = date.today() - timedelta(days=query.posted_within_days)
        for page in range(self.max_pages):
            data = self._page(query.title, page)
            results = data.get("results") or []
            for r in results:
                job = self.to_raw(r)
                if job and (job.posted_at is None or job.posted_at.date() >= cutoff):
                    yield job
            if len(results) < self.page_size:
                break
            time.sleep(self.min_interval)

    def to_raw(self, r: dict[str, Any]) -> RawJob | None:
        meta = r.get("metadata") or {}
        if (r.get("status") or {}).get("jobStatus") not in (None, "Open", "Re-open"):
            return None
        company = (
            (r.get("hiringCompany") or {}).get("name")
            or (r.get("postedCompany") or {}).get("name")
            or "Unknown"
        )
        sal = r.get("salary") or {}
        stype = ((sal.get("type") or {}).get("salaryType") or "").lower()
        period = (
            SalaryPeriod.ANNUAL
            if "annual" in stype or "year" in stype
            else SalaryPeriod.MONTHLY
            if sal
            else None
        )
        hide = meta.get("isHideSalary")
        addr = r.get("address") or {}
        posted = meta.get("newPostingDate") or meta.get("originalPostingDate")
        return RawJob(
            source=self.name,
            external_id=r["uuid"],
            url=meta.get("jobDetailsUrl") or f"https://www.mycareersfuture.gov.sg/job/{r['uuid']}",
            title=r["title"],
            company=company.title() if company.isupper() else company,
            location="Overseas" if addr.get("isOverseas") else "Singapore",
            country_hint=None if addr.get("isOverseas") else Country.SG,
            description=r.get("description") or "",
            salary_min=None if hide else sal.get("minimum"),
            salary_max=None if hide else sal.get("maximum"),
            salary_currency=None if hide or not sal else "SGD",
            salary_period=None if hide else period,
            employment_type=", ".join(e["employmentType"] for e in r.get("employmentTypes", [])),
            posted_at=datetime.fromisoformat(posted).replace(tzinfo=UTC) if posted else None,
            payload={
                "skills": [s["skill"] for s in r.get("skills", [])],
                "position_levels": [p["position"] for p in r.get("positionLevels", [])],
                "min_years_experience": r.get("minimumYearsExperience"),
                "applications": meta.get("totalNumberJobApplication"),
                "views": meta.get("totalNumberOfView"),
            },
        )
