"""LinkedIn / Indeed via python-jobspy. OPT-IN ONLY.

These sites forbid automated scraping in their Terms of Service and may rate-limit or
block you. JobRadar ships this adapter disabled; enable it only if you accept that:

    pip install 'jobradar-sources-jobspy[scrape]'
    sources: { linkedin: { enabled: true, results_wanted: 30 } }
"""

from __future__ import annotations

import logging
import math
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime
from typing import Any

from jobradar_core.models import Country, RawJob, SalaryPeriod, SearchQuery

log = logging.getLogger(__name__)

_COUNTRY = {Country.MY: ("malaysia", "Malaysia"), Country.SG: ("singapore", "Singapore")}
_INTERVAL = {"yearly": SalaryPeriod.ANNUAL, "monthly": SalaryPeriod.MONTHLY}


def _clean(v: Any) -> Any:
    """pandas NaN/NaT -> None."""
    if v is None:
        return None
    if isinstance(v, float) and math.isnan(v):
        return None
    if str(v) in ("NaT", "nan", "None"):
        return None
    return v


def _load_scraper() -> Callable[..., Any]:
    try:
        from jobspy import scrape_jobs
    except ImportError as e:  # pragma: no cover - depends on optional extra
        raise RuntimeError(
            "python-jobspy is not installed. Run: pip install 'jobradar-sources-jobspy[scrape]'"
        ) from e
    fn: Callable[..., Any] = scrape_jobs
    return fn


class _JobSpySource:
    name = "jobspy"
    site = ""
    version = "0.1.0"
    supports_query = True

    def __init__(
        self, results_wanted: int = 30, scraper: Callable[..., Any] | None = None, **_: object
    ) -> None:
        self.results_wanted = results_wanted
        self._scraper = scraper

    def search(self, query: SearchQuery) -> Iterator[RawJob]:
        if query.country not in _COUNTRY:
            return
        indeed_country, location = _COUNTRY[query.country]
        scrape = self._scraper or _load_scraper()
        df = scrape(
            site_name=[self.site],
            search_term=query.title,
            location=query.city or location,
            country_indeed=indeed_country,
            results_wanted=self.results_wanted,
            hours_old=query.posted_within_days * 24,
            linkedin_fetch_description=True,
        )
        for rec in df.to_dict("records"):
            r = {k: _clean(v) for k, v in rec.items()}
            if not r.get("job_url") or not r.get("title"):
                continue
            posted = r.get("date_posted")
            if isinstance(posted, date) and not isinstance(posted, datetime):
                posted = datetime(posted.year, posted.month, posted.day, tzinfo=UTC)
            yield RawJob(
                source=self.name,
                external_id=str(r.get("id") or r["job_url"]),
                url=r["job_url"],
                title=r["title"],
                company=r.get("company") or "Unknown",
                location=r.get("location"),
                country_hint=query.country,
                description=r.get("description") or "",
                salary_min=r.get("min_amount"),
                salary_max=r.get("max_amount"),
                salary_currency=r.get("currency"),
                salary_period=_INTERVAL.get(str(r.get("interval") or "").lower()),
                employment_type=r.get("job_type"),
                remote_hint=bool(r.get("is_remote")) or None,
                posted_at=posted if isinstance(posted, datetime) else None,
            )


class LinkedInSource(_JobSpySource):
    name = "linkedin"
    site = "linkedin"


class IndeedSource(_JobSpySource):
    name = "indeed"
    site = "indeed"
