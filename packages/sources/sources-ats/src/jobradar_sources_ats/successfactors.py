"""SAP SuccessFactors career sites ("Recruiting Marketing" sites such as
careers.<company>.com/job/<title>/<id>/), read the way search engines read them: the site's
own ``sitemap.xml`` lists every open job, and each job page carries schema.org JobPosting
microdata (title, date posted, location, description).

Board token: the career site's host, e.g. ``careers.alliancebank.com.my`` (a URL works too).
Titles are pre-filtered on the job URL (it contains the title) before a page is fetched,
and jobs whose location names another country are dropped.
"""

from __future__ import annotations

import html
import re
from collections.abc import Iterator
from datetime import UTC, datetime
from html.parser import HTMLParser
from typing import Any
from urllib.parse import unquote, urlsplit

from jobradar_core.models import RawJob

from ._http import PoliteClient
from .base import BoardSource
from .workday import DEFAULT_TITLE_KEYWORDS

_LOC = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>")
COUNTRY_RX = {
    "my": re.compile(
        r"\b(MY|Malaysia|Kuala Lumpur|Selangor|Penang|Johor|Cyberjaya|Petaling Jaya)\b"
    ),
    "sg": re.compile(r"\b(SG|Singapore)\b"),
}
_ANY_COUNTRY = re.compile(r"\b[A-Z]{2}\b")


def parse_host(board: str) -> str:
    b = board.strip()
    host = urlsplit(b).netloc if "://" in b else b.split("/")[0]
    if not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", host.lower()):
        raise ValueError(f"not a career-site host: {board!r}")
    return host.lower()


class _Posting(HTMLParser):
    """Collects schema.org itemprops: text or `content` for simple ones, inner HTML for
    the description."""

    SIMPLE: frozenset[str] = frozenset(
        {"title", "datePosted", "validThrough", "streetAddress", "addressLocality",
         "addressRegion", "addressCountry", "employmentType"}
    )  # fmt: skip

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.props: dict[str, str] = {}
        self._text_for: tuple[str, int] | None = None  # (prop, depth when opened)
        self._desc_depth: int | None = None
        self._depth = 0
        self.desc: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if self._desc_depth is not None:
            self.desc.append(self.get_starttag_text() or "")
        self._depth += 1
        prop = a.get("itemprop")
        if prop == "description" and self._desc_depth is None and "description" not in self.props:
            self._desc_depth = self._depth
            self.props["description"] = ""
        elif prop in self.SIMPLE and prop not in self.props:
            if a.get("content"):
                self.props[prop] = a["content"] or ""
            else:
                self.props[prop] = ""
                self._text_for = (prop, self._depth)

    def handle_endtag(self, tag: str) -> None:
        if self._desc_depth is not None:
            if self._depth == self._desc_depth:
                self._desc_depth = None
            else:
                self.desc.append(f"</{tag}>")
        if self._text_for and self._depth == self._text_for[1]:
            self._text_for = None
        self._depth -= 1

    def handle_data(self, data: str) -> None:
        if self._desc_depth is not None:
            self.desc.append(data)
        if self._text_for:
            k = self._text_for[0]
            self.props[k] = self.props[k] + data


def parse_posting(html: str) -> dict[str, str]:
    p = _Posting()
    p.feed(html)
    out = {k: re.sub(r"\s+", " ", v).strip() for k, v in p.props.items() if k != "description"}
    out["description"] = "".join(p.desc).strip()
    return out


def _date(s: str | None) -> datetime | None:
    if not s:
        return None
    for fmt in ("%a %b %d %H:%M:%S UTC %Y", "%Y-%m-%d", "%Y-%m-%dT%H:%M:%S%z"):
        try:
            d = datetime.strptime(s, fmt)
            return d if d.tzinfo else d.replace(tzinfo=UTC)
        except ValueError:
            continue
    return None


class SuccessFactorsSource(BoardSource):
    name = "successfactors"
    version = "0.1.0"

    def __init__(
        self,
        boards: list[str] | None = None,
        countries: list[str] | None = None,
        title_keywords: list[str] | None = None,
        max_jobs: int = 300,
        client: PoliteClient | None = None,
        **kw: Any,
    ) -> None:
        super().__init__(boards, client=client or PoliteClient(min_interval=1.5), **kw)
        self.countries = [c.lower() for c in (countries or ["my", "sg"])]
        kws = DEFAULT_TITLE_KEYWORDS if title_keywords is None else title_keywords
        self.title_rx = (
            re.compile(r"\b(" + "|".join(re.escape(k) for k in kws) + r")\b", re.I) if kws else None
        )
        self.max_jobs = max_jobs

    def company_name(self, board: str, fallback: str | None = None) -> str:
        if self.names.get(board) or fallback:
            return self.names.get(board) or fallback or ""
        parts = parse_host(board).split(".")
        core = next((x for x in parts if x not in {"careers", "career", "jobs", "www"}), parts[0])
        return core.replace("-", " ").title()

    def job_urls(self, host: str) -> list[str]:
        text = self.http.get_text(f"https://{host}/sitemap.xml")
        locs = [html.unescape(u) for u in _LOC.findall(text)]
        if "<sitemapindex" in text:  # an index: follow the English (or first) sitemaps
            subs = [u for u in locs if "/en" in u] or locs[:1]
            locs = [html.unescape(u) for s in subs[:3] for u in _LOC.findall(self.http.get_text(s))]
        return list(dict.fromkeys(u for u in locs if "/job/" in u))

    def count(self, board: str) -> int:
        """Open jobs listed in the site's sitemap (every country the site covers)."""
        return len(self.job_urls(parse_host(board)))

    def _country_ok(self, where: str) -> bool:
        if not where:
            return True  # no location given: the company is on your list, keep it
        if any(COUNTRY_RX[c].search(where) for c in self.countries if c in COUNTRY_RX):
            return True
        return not _ANY_COUNTRY.search(where) and not re.search(
            r"[A-Z][a-z]+,\s*[A-Z][a-z]+", where
        )

    def fetch_board(self, board: str) -> Iterator[RawJob]:
        host = parse_host(board)
        fetched = 0
        for url in self.job_urls(host):
            slug = unquote(urlsplit(url).path).replace("-", " ")
            if self.title_rx and not self.title_rx.search(slug):
                continue
            if fetched >= self.max_jobs:
                return
            fetched += 1
            p = parse_posting(self.http.get_text(url))
            where = ", ".join(
                x
                for k in ("streetAddress", "addressLocality", "addressRegion", "addressCountry")
                if (x := p.get(k))
            )
            if not p.get("title") or not self._country_ok(where):
                continue
            m = re.search(r"/(\d{5,})/?$", urlsplit(url).path)
            yield RawJob(
                source=self.name,
                external_id=f"{host}:{m.group(1) if m else urlsplit(url).path}",
                url=url,
                title=p["title"],
                company=self.company_name(board),
                location=where or None,
                description=p.get("description", ""),
                employment_type=p.get("employmentType") or None,
                posted_at=_date(p.get("datePosted")),
                payload={
                    "board": host,
                    "valid_through": (
                        vt.isoformat() if (vt := _date(p.get("validThrough"))) else None
                    ),
                },
            )
