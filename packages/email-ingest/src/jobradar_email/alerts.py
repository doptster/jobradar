"""Parse job-alert emails (LinkedIn, JobStreet, Indeed, ...) into RawJobs.

Alert emails are lists of job cards: a link to the posting whose text is the title,
followed by company and location lines. We walk the HTML as a stream of (text, href)
runs, so small layout changes between senders don't break parsing.
"""

from __future__ import annotations

import hashlib
import re
from html.parser import HTMLParser
from urllib.parse import urlsplit, urlunsplit

from jobradar_core.models import Country, RawJob

from .models import EmailMessage

JOB_URL = re.compile(
    r"linkedin\.com/(?:comm/)?jobs/view/(\d+)|jobstreet\.com(?:\.\w+)?/(?:[\w-]+/)?job/(\d+)|"
    r"indeed\.com/[^\s\"']*?[?&]jk=([0-9a-f]+)|hiredly\.com/jobs/([\w-]+)|"
    r"glints\.com/\w+/opportunities/jobs/[\w-]+/([\w-]+)|"
    r"nodeflair\.com/jobs/([\w-]+)|"
    r"mycareersfuture\.gov\.sg/job/[\w-]+/[\w-]*?([0-9a-f]{32})",
    re.I,
)
#: known job sites, by host fragment: the site name used in the job's id and in Coverage
SITES = ("linkedin", "jobstreet", "indeed", "hiredly", "glints", "nodeflair", "mycareersfuture")
_SKIP_TEXT = re.compile(
    r"^(apply|view job|see all|save|easy apply|promoted|actively recruiting|"
    r"\d+ (applicants?|connections?)|be an early applicant|new|"
    r"\d+ (hours?|days?|weeks?) ago|unsubscribe)\b",
    re.I,
)

#: A pay line on a job card: "RM 15,000 - RM 20,000 per month", "MYR 15K/month - 20K/month",
#: "S$12,000 - S$15,000 a month". Passed on as `salary_text`; the normalizer parses it.
_SALARY = re.compile(r"(?:\bRM|\bMYR|S\$|\bSGD|\bUSD|\$)\s?\d[\d,.]*\s?[kK]?\b", re.I)


class _Runs(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.runs: list[tuple[str, str | None]] = []
        self._href: list[str | None] = []
        self._hidden = 0  # inside <style>/<script>: CSS and code aren't text

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            self._href.append(dict(attrs).get("href"))
        elif tag in ("style", "script"):
            self._hidden += 1

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._href:
            self._href.pop()
        elif tag in ("style", "script") and self._hidden:
            self._hidden -= 1

    def handle_data(self, data: str) -> None:
        t = re.sub(r"\s+", " ", data).strip()
        if t and not self._hidden:
            self.runs.append((t, self._href[-1] if self._href else None))


def _job_id(href: str | None) -> str | None:
    hit = JOB_URL.search(href or "")
    return next(g for g in hit.groups() if g) if hit else None


def _clean_url(u: str) -> str:
    p = urlsplit(u)
    if "indeed.com" in p.netloc and (jk := re.search(r"(?:^|&)jk=([0-9a-f]+)", p.query)):
        return f"https://{p.netloc}/viewjob?jk={jk.group(1)}"  # drop tracking params
    keep_query = ""
    return urlunsplit((p.scheme or "https", p.netloc, p.path, keep_query, ""))


def _country(loc: str) -> Country | None:
    low = loc.lower()
    if "singapore" in low:
        return Country.SG
    if re.search(
        r"malaysia|kuala lumpur|\bkl\b|selangor|penang|johor|cyberjaya|petaling|putrajaya|"
        r"shah alam|subang|bangsar",
        low,
    ):
        return Country.MY
    return None


def parse_alert(m: EmailMessage) -> list[RawJob]:
    p = _Runs()
    p.feed(m.html or "")
    runs = p.runs
    jobs: dict[str, RawJob] = {}
    seen: set[str] = set()  # a card's first run is its title; later runs of it are details
    for i, (text, href) in enumerate(runs):
        job_id = _job_id(href)
        if not job_id or _SKIP_TEXT.match(text) or len(text) < 4 or job_id in seen:
            continue
        seen.add(job_id)
        after: list[str] = []
        for t, h in runs[i + 1 : i + 8]:
            if _SKIP_TEXT.match(t):
                continue
            other = _job_id(h)
            if other and other != job_id:
                break  # next job card starts
            if h and not other:
                continue  # an unrelated link ("View all jobs")
            after.append(t)  # plain text, or a line linking to this same job (LinkedIn 2026)
        pay = next((t for t in after if _SALARY.search(t)), None)
        after = [t for t in after if t is not pay]
        company = after[0] if after else ""
        location = after[1] if len(after) > 1 else ""
        if "·" in company:  # "Acme · Kuala Lumpur" on one line
            company, _, loc = (x.strip() for x in company.partition("·"))
            location = loc or location
        if not company:
            continue
        host = urlsplit(href or "").netloc.lower()
        site = next((k for k in SITES if k in host), host)
        if site == "mycareersfuture" and not location:
            location = "Singapore"  # MCF only lists Singapore jobs
        jobs[job_id] = RawJob(
            source="email_alerts",
            external_id=f"{site}:{job_id}",
            url=_clean_url(href or ""),
            title=text,
            company=company,
            location=location or None,
            country_hint=_country(location),
            remote_hint=("remote" in location.lower()) or None,
            salary_text=pay,
            posted_at=m.date,
            payload={"alert_from": m.from_addr, "site": site},
        )
    return list(jobs.values())


def alert_id(m: EmailMessage) -> str:
    return hashlib.sha1(m.message_id.encode()).hexdigest()[:12]
