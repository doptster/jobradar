"""Remote jobs from Remotive's public API, kept only when you could take them from MY/SG.

Remotive's API terms (github.com/remotive-com/remote-jobs-api): jobs may be shared on with
a link back to the Remotive URL and Remotive named as the source; fetch at most ~4 times a
day and never more than 2 requests a minute; don't resubmit the jobs to other job boards.
So: one request per category per crawl, 35 s apart, every job links to its Remotive page
and carries "via Remotive". Listings are delayed 24 hours by Remotive.

We Work Remotely was considered and left out: its terms couldn't be confirmed.
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Iterator
from datetime import datetime
from html import unescape
from typing import Any

import httpx
from jobradar_core.models import Country, RawJob, SearchQuery

log = logging.getLogger(__name__)
API = "https://remotive.com/api/remote-jobs"
USER_AGENT = "JobRadar/0.2 (+https://github.com/doptster/jobradar; personal job search)"

#: "candidate_required_location" values you can work from in Malaysia or Singapore
_OK = re.compile(
    r"worldwide|anywhere|global|\bremote\b$|apac|asia|south[- ]?east asia|\bsea\b|malaysia|"
    r"singapore|utc ?\+ ?[5-9]|gmt ?\+ ?[5-9]",
    re.I,
)
#: ... and ones that rule you out even when they also say e.g. "Worldwide (US preferred)"
_ONLY = re.compile(r"\b(only|must be (based|located) in|residents? of)\b", re.I)


def location_ok(where: str | None) -> bool:
    w = (where or "").strip()
    if not w:
        return False  # unknown: Remotive usually means US/EU then
    if _ONLY.search(w) and not re.search(r"malaysia|singapore|apac|asia", w, re.I):
        return False
    return bool(_OK.search(w))


def _text(html: str) -> str:
    t = re.sub(r"<(br|/p|/li|/h\d)[^>]*>", "\n", html or "", flags=re.I)
    t = unescape(re.sub(r"<[^>]+>", " ", t))
    return re.sub(r"[ \t]+", " ", re.sub(r"\n\s*\n+", "\n", t)).strip()


class RemoteBoardsSource:
    name = "remote_boards"
    version = "0.1.0"
    supports_query = False  # one fetch per category per crawl, not per title

    def __init__(
        self,
        categories: list[str] | None = None,
        country: str = "MY",
        min_interval: float = 35.0,
        client: httpx.Client | None = None,
        **_: object,
    ) -> None:
        self.categories = categories or ["software-dev", "devops"]
        self.country = Country(country.upper())  # where you'd work from
        self.min_interval = min_interval
        self.c = client or httpx.Client(timeout=40, headers={"User-Agent": USER_AGENT})

    def _fetch(self, category: str) -> list[dict[str, Any]]:
        r = self.c.get(API, params={"category": category})
        r.raise_for_status()
        jobs: list[dict[str, Any]] = r.json().get("jobs") or []
        return jobs

    def search(self, query: SearchQuery | None = None) -> Iterator[RawJob]:
        seen: set[int] = set()
        for i, cat in enumerate(self.categories):
            if i:
                time.sleep(self.min_interval)
            for j in self._fetch(cat):
                if j.get("id") in seen or not location_ok(j.get("candidate_required_location")):
                    continue
                seen.add(j["id"])
                if raw := self.to_raw(j):
                    yield raw

    def to_raw(self, j: dict[str, Any]) -> RawJob | None:
        if not j.get("url") or not j.get("title") or not j.get("company_name"):
            return None
        where = j.get("candidate_required_location") or "Worldwide"
        posted = None
        if j.get("publication_date"):
            try:
                posted = datetime.fromisoformat(j["publication_date"])
            except ValueError:
                posted = None
        desc = _text(j.get("description") or "")
        if pay := (j.get("salary") or "").strip():
            desc = f"Salary (as listed on Remotive): {pay}\n\n{desc}"
        return RawJob(
            source=self.name,
            external_id=f"remotive:{j['id']}",
            url=j["url"],  # the Remotive page: required by their terms
            title=j["title"].strip(),
            company=j["company_name"].strip(),
            location=f"Remote ({where})",
            country_hint=self.country,
            remote_hint=True,
            description=f"{desc}\n\nVia Remotive (remotive.com).",
            employment_type=(j.get("job_type") or None),
            posted_at=posted,
            payload={"via": "Remotive", "where": where, "category": j.get("category")},
        )
