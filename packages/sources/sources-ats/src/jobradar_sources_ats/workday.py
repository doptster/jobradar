"""Workday career sites (<tenant>.<wdN>.myworkdayjobs.com/<site>), via the JSON API the
site itself uses. Many large employers hiring in Malaysia and Singapore (banks' tech hubs,
semiconductor and MNC engineering centres) only post here.

Board token: ``tenant/wdN/site``, from the careers URL, e.g.
https://intel.wd1.myworkdayjobs.com/External -> ``intel/wd1/External``. A full careers URL
works too.

Workday rate-limits hard (Cloudflare 429s), so requests are paced several seconds apart per
host with long back-offs. Only jobs in `countries` are listed (via the site's own country
filter), and only titles matching `title_keywords` get their full ad fetched.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
from jobradar_core.models import RawJob

from ._http import PoliteClient
from .base import BoardSource

COUNTRY_NAMES = {"my": "Malaysia", "sg": "Singapore"}

#: Titles worth a detail request by default (big employers list hundreds of factory, sales
#: and finance roles). Set `title_keywords: []` to fetch every job in your countries.
DEFAULT_TITLE_KEYWORDS = [
    "engineer", "engineering", "developer", "software", "data", "platform", "architect",
    "devops", "sre", "reliability", "security", "cloud", "infrastructure", "machine learning",
    "ml", "ai", "technology", "technical", "tech lead", "head of", "director", "product",
    "qa", "test", "analytics", "scientist", "firmware", "systems",
]  # fmt: skip

_TOKEN = re.compile(r"^([\w-]+)/(wd\d+)/([\w-]+)$")
_URL = re.compile(r"https?://([\w-]+)\.(wd\d+)\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?([\w-]+)")
_POSTED = re.compile(r"Posted (Today|Yesterday|(\d+)\+? Days? Ago)", re.I)


def parse_board(board: str) -> tuple[str, str, str]:
    """``tenant/wdN/site`` or a careers URL -> (tenant, wdN, site)."""
    m = _TOKEN.match(board.strip()) or _URL.match(board.strip())
    if not m:
        raise ValueError(f"not a Workday board: {board!r} (expected tenant/wdN/site)")
    return m.group(1), m.group(2), m.group(3)


def _posted(text: str | None, today: date) -> datetime | None:
    m = _POSTED.search(text or "")
    if not m:
        return None
    word = m.group(1).lower()
    days = 0 if word == "today" else 1 if word == "yesterday" else int(m.group(2))
    return datetime.combine(today - timedelta(days=days), datetime.min.time(), tzinfo=UTC)


def _country_ids(facets: list[dict[str, Any]], names: set[str]) -> tuple[str, list[str]] | None:
    """Find the site's country facet and the ids of the wanted countries in it."""
    best: tuple[str, list[str]] | None = None
    stack = list(facets)
    while stack:
        f = stack.pop(0)
        vals = f.get("values") or []
        ids = [v["id"] for v in vals if v.get("descriptor") in names and v.get("id")]
        param = f.get("facetParameter") or ""
        if ids and (best is None or "country" in param.lower()):
            best = (param, ids)
        stack += [v for v in vals if isinstance(v, dict) and v.get("values")]
    return best


class WorkdaySource(BoardSource):
    name = "workday"
    version = "0.1.0"
    page_size = 20  # the API's maximum

    def __init__(
        self,
        boards: list[str] | None = None,
        countries: list[str] | None = None,
        title_keywords: list[str] | None = None,
        max_jobs: int = 300,
        client: PoliteClient | None = None,
        **kw: Any,
    ) -> None:
        super().__init__(
            boards,
            client=client or PoliteClient(min_interval=4, retries=3, backoff=15, max_backoff=60),
            **kw,
        )
        self.countries = [c.lower() for c in (countries or ["my", "sg"])]
        kws = DEFAULT_TITLE_KEYWORDS if title_keywords is None else title_keywords
        self.title_rx = (
            re.compile(r"\b(" + "|".join(re.escape(k) for k in kws) + r")\b", re.I) if kws else None
        )
        self.max_jobs = max_jobs
        self.today = datetime.now(UTC).date()

    def company_name(self, board: str, fallback: str | None = None) -> str:
        return self.names.get(board) or fallback or parse_board(board)[0].replace("-", " ").title()

    def _list(self, base: str) -> Iterator[dict[str, Any]]:
        names = {COUNTRY_NAMES.get(c, c) for c in self.countries}
        first = self.http.post_json(
            f"{base}/jobs",
            {"limit": self.page_size, "offset": 0, "searchText": "", "appliedFacets": {}},
        )
        facet = _country_ids(first.get("facets") or [], names)
        if facet is None:  # no country filter on this site: filter on the location text
            rx = re.compile("|".join(map(re.escape, names)), re.I)
            seen = 0
            page = first
            while True:
                items = page.get("jobPostings") or []
                yield from (p for p in items if rx.search(p.get("locationsText") or ""))
                seen += len(items)
                if not items or seen >= min(int(page.get("total") or 0), 2000):
                    return
                page = self.http.post_json(
                    f"{base}/jobs",
                    {
                        "limit": self.page_size,
                        "offset": seen,
                        "searchText": "",
                        "appliedFacets": {},
                    },
                )
        param, ids = facet
        offset, total = 0, None
        while total is None or offset < min(total, 2000):
            page = self.http.post_json(
                f"{base}/jobs",
                {
                    "limit": self.page_size,
                    "offset": offset,
                    "searchText": "",
                    "appliedFacets": {param: ids},
                },
            )
            items = page.get("jobPostings") or []
            total = int(page.get("total") or 0) if total is None else total
            yield from items
            if not items:
                return
            offset += len(items)

    def count(self, board: str) -> int:
        """Open jobs in your countries, from one listing request (the country facet's counts)."""
        tenant, wd, site = parse_board(board)
        base = f"https://{tenant}.{wd}.myworkdayjobs.com/wday/cxs/{tenant}/{site}"
        page = self.http.post_json(
            f"{base}/jobs", {"limit": 1, "offset": 0, "searchText": "", "appliedFacets": {}}
        )
        names = {COUNTRY_NAMES.get(c, c) for c in self.countries}
        n, stack = 0, list(page.get("facets") or [])
        found = False
        while stack:
            f = stack.pop(0)
            vals = f.get("values") or []
            if "country" in (f.get("facetParameter") or "").lower() and not found:
                hits = [v for v in vals if v.get("descriptor") in names]
                if hits:
                    found = True
                    n = sum(int(v.get("count") or 0) for v in hits)
            stack += [v for v in vals if isinstance(v, dict) and v.get("values")]
        return n

    def fetch_board(self, board: str) -> Iterator[RawJob]:
        tenant, wd, site = parse_board(board)
        host = f"https://{tenant}.{wd}.myworkdayjobs.com"
        base = f"{host}/wday/cxs/{tenant}/{site}"
        fetched = failures = 0
        for p in self._list(base):
            title = p.get("title") or ""
            path = p.get("externalPath") or ""
            if not path or (self.title_rx and not self.title_rx.search(title)):
                continue
            if fetched >= self.max_jobs:
                return
            fetched += 1
            d: dict[str, Any] = {}
            if failures < 3:  # after 3 refusals in a row, list the rest without their ads
                try:
                    d = self.http.get_json(f"{base}{path}")
                    failures = 0
                except httpx.HTTPError as e:
                    failures += 1
                    self.board_errors[board] = f"job ads rate-limited ({type(e).__name__})"
            info = d.get("jobPostingInfo") or {}
            start = info.get("startDate")
            posted = (
                datetime.combine(date.fromisoformat(start[:10]), datetime.min.time(), tzinfo=UTC)
                if start
                else _posted(info.get("postedOn") or p.get("postedOn"), self.today)
            )
            org = (d.get("hiringOrganization") or {}).get("name")
            yield RawJob(
                source=self.name,
                external_id=f"{tenant}:{path.rsplit('_', 1)[-1]}",  # one per posting
                url=info.get("externalUrl") or f"{host}/{site}{path}",
                title=info.get("title") or title,
                company=self.company_name(board, org),
                location=info.get("location") or p.get("locationsText"),
                description=info.get("jobDescription") or "",
                employment_type=info.get("timeType"),
                remote_hint=bool(re.search(r"\bremote\b", info.get("location") or "", re.I))
                or None,
                posted_at=posted,
                payload={
                    "board": board,
                    "ad": bool(info),  # False: listed without its ad (rate-limited)
                    "req": info.get("jobReqId"),
                    "country": (info.get("country") or {}).get("descriptor"),
                },
            )
