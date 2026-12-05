"""Jobs you add yourself (a recruiter DM, a link), and why the crawl didn't show them.

`diagnose()` lists every reason in plain words, each with the fix: the source isn't crawled,
a recruiter posted it for an unnamed client, the company isn't watched, your filters drop it
(the same check the crawl uses), Tuning hides it, or its fit is under the Apply-now bar.
"""

from __future__ import annotations

import hashlib
import logging
import re
from typing import Any
from urllib.parse import urlsplit

from jobradar_core import registry
from jobradar_core.config import AppConfig
from jobradar_core.models import Country, FitScore, Job, RawJob, company_key
from pydantic import BaseModel, Field

log = logging.getLogger(__name__)

#: Sites JobRadar doesn't crawl (their terms forbid scraping), and how to cover them instead.
UNCRAWLED = {
    "linkedin.com": "LinkedIn",
    "jobstreet.com": "JobStreet",
    "indeed.com": "Indeed",
    "glassdoor.com": "Glassdoor",
}
_RECRUITER_TEXT = re.compile(
    r"\b(our client|on behalf of (our|a) client|confidential client|the client is|"
    r"client is an?|about the client)\b",
    re.I,
)
_RECRUITER_NAME = re.compile(
    r"\b(recruit\w*|consult\w*|search|talent|staffing|headhunt\w*|hays|randstad|persol|"
    r"michael page|robert walters|adecco|manpower|kelly services|hudson|morgan mckinley|"
    r"links international|"
    r"achieve career|talent\w*|ikas|kerry consulting|people ?search)\b",
    re.I,
)
_UNNAMED = re.compile(r"^\s*(|client|confidential|undisclosed|unnamed|n/?a|-)\s*$", re.I)


class Reason(BaseModel):
    code: str
    text: str  # what happened, in plain words
    fix: str | None = None  # what to do about it
    fix_href: str | None = None  # where in the app (relative URL)


class BoardHit(BaseModel):
    ats: str
    board: str
    jobs: int


class Diagnosis(BaseModel):
    in_list: bool  # the job was already in your list
    reasons: list[Reason] = Field(default_factory=list)
    board: BoardHit | None = None  # the company's own board, if one was found
    fit: float | None = None
    hidden: str | None = None
    apply_now: bool = False


def manual_raw(
    *,
    title: str,
    description: str,
    company: str = "",
    url: str = "",
    location: str = "",
    salary_min: float | None = None,
    salary_max: float | None = None,
    salary_currency: str | None = None,
    country: Country | None = None,
) -> RawJob:
    """A RawJob for a job you pasted. The id is a hash of the link (or of the text)."""
    ident = hashlib.sha1((url.strip() or f"{title}|{description[:2000]}").encode()).hexdigest()
    return RawJob(
        source="manual",
        external_id=ident[:16],
        url=url.strip() or f"manual:{ident[:16]}",
        title=title.strip(),
        company=company.strip() or "Recruiter (client not named)",
        location=location.strip() or None,
        description=description,
        salary_min=salary_min,
        salary_max=salary_max,
        salary_currency=salary_currency,
        country_hint=country,
    )


def is_recruiter(job: Job) -> bool:
    company = job.company or ""
    return bool(
        _UNNAMED.match(company)
        or "client not named" in company.lower()
        or _RECRUITER_NAME.search(company)
        or _RECRUITER_TEXT.search(job.description[:3000])
    )


def _uncrawled_site(url: str) -> str | None:
    host = urlsplit(url).netloc.lower()
    return next((name for dom, name in UNCRAWLED.items() if host.endswith(dom)), None)


def watched_companies(cfg: AppConfig) -> set[str]:
    """company_key of every company on your board watchlists."""
    from .employers import known_boards

    known = known_boards()
    out: set[str] = set()
    for key, sc in cfg.sources.items():
        opts: dict[str, Any] = sc.model_dump()
        names: dict[str, str] = {**known.get(sc.impl or key, {}), **(opts.get("names") or {})}
        for b in opts.get("boards") or []:
            out.add(company_key(names.get(b) or b.replace("-", " ")))
    return out


def find_board(company: str) -> BoardHit | None:
    """The starter list first (no request); else try the company's name as a board on each
    ATS (one request each, at most 4)."""
    from .employers import starter_by_company

    known = starter_by_company().get(company_key(company))
    if known is not None:
        return BoardHit(ats=known.ats, board=known.board, jobs=known.open or 0)
    slug = re.sub(r"[^a-z0-9]+", "", company_key(company))
    if not slug:
        return None
    tries = [
        ("greenhouse", slug),
        ("lever", slug),
        ("ashby", slug),
        ("smartrecruiters", re.sub(r"[^A-Za-z0-9]+", "", company.split(" Pte")[0].title())),
    ]
    for ats, board in tries:
        try:
            src = registry.create("sources", ats, boards=[board])
            if ats == "smartrecruiters":
                n = sum(1 for c in src.countries for _ in src._list(board, c))
            else:
                n = sum(1 for _ in src.fetch_board(board))
        except Exception:  # 404 / not on this ATS
            continue
        if n:
            return BoardHit(ats=ats, board=board, jobs=n)
    return None


def diagnose(
    cfg: AppConfig,
    job: Job,
    fit: FitScore | None,
    why_not: list[tuple[str, str]],
    in_list: bool,
    probe: bool = True,
) -> Diagnosis:
    reasons: list[Reason] = []
    if in_list:
        reasons.append(
            Reason(
                code="in_list",
                text="It was already in your JobRadar list; your link was added as another source.",
            )
        )
    site = _uncrawled_site(job.url)
    if site:
        reasons.append(
            Reason(
                code="site",
                text=f"It's on {site}, which JobRadar doesn't crawl (its terms forbid scraping).",
                fix=f"Turn on job-alert email import so {site} alerts come in automatically.",
                fix_href="/settings",
            )
        )
    recruiter = is_recruiter(job)
    board = None
    if recruiter:
        reasons.append(
            Reason(
                code="recruiter",
                text="A recruiter posted it for a client they don't name, so there's no company "
                "board JobRadar could have watched.",
                fix="Recruiter posts reach you through LinkedIn / JobStreet alerts or DMs; add "
                "them here when you see one.",
            )
        )
    elif company_key(job.company) not in watched_companies(cfg):
        board = find_board(job.company) if probe else None
        reasons.append(
            Reason(
                code="not_watched",
                text=f"{job.company} isn't on your company watchlist.",
                fix=f"Watch {job.company} on {board.ats.title()} ({board.jobs} open jobs)."
                if board
                else "Add its careers board in Settings → Companies if it has one.",
                fix_href=None if board else "/settings",
            )
        )
    for code, detail in why_not:
        if code == "country":
            reasons.append(
                Reason(
                    code=code,
                    text=f"It's in {detail}, which isn't one of your regions.",
                    fix="Add the country in Settings → Where & pay.",
                    fix_href="/settings",
                )
            )
        elif code == "level":
            reasons.append(
                Reason(
                    code=code,
                    text=f"It's a {detail}-level role, and '{detail}' isn't in your target levels, "
                    "so the crawl would have dropped it.",
                    fix=f"Add '{detail}' to your levels in Settings → Roles if you want these.",
                    fix_href="/settings",
                )
            )
        elif code == "keyword":
            reasons.append(
                Reason(
                    code=code,
                    text=f"Its title contains '{detail}', which you hide.",
                    fix="Remove it from Tuning → Keywords.",
                    fix_href="/tuning",
                )
            )
        elif code == "company":
            reasons.append(Reason(code=code, text=f"You excluded {detail}.", fix_href="/settings"))
        elif code == "family":
            reasons.append(
                Reason(
                    code=code,
                    text=f"Its title reads as {detail}, outside the kind of roles you search for.",
                    fix="Add a title like it to your search titles in Settings → Roles.",
                    fix_href="/settings",
                )
            )
    if fit is not None and fit.hidden:
        reasons.append(
            Reason(code="hidden", text=f"Your tuning hides it: {fit.hidden}.", fix_href="/tuning")
        )
    bar = cfg.search.top_picks.min_fit
    if fit is not None and not fit.hidden and fit.score < bar:
        reasons.append(
            Reason(
                code="below_bar",
                text=f"Its fit for you is {round(fit.score)}, under your Apply-now bar of "
                f"{round(bar)}, so it would sit lower in the list.",
                fix="See 'How your experience matches this role' below for what drives it.",
            )
        )
    return Diagnosis(
        in_list=in_list,
        reasons=reasons,
        board=board,
        fit=fit.score if fit else None,
        hidden=fit.hidden if fit else None,
        apply_now=bool(fit and not fit.hidden and fit.score >= bar),
    )


# ---- "Fill from text": a best guess at title, company and location from pasted text ----

_ROLE = re.compile(
    r"\b((?:head|director|vp|vice president) of [a-z][a-z &/-]{2,40}?"
    r"|(?:chief [a-z]+ officer|cto|cio)"
    r"|(?:senior |staff |principal |lead |junior )?(?:software |backend |back-end |frontend |"
    r"front-end |full[- ]?stack |data |platform |mobile |devops |site reliability |ml |qa )?"
    r"(?:engineering manager|engineer|developer|architect|tech lead))\b",
    re.I,
)
_PLACES = [
    (re.compile(r"\b(kuala lumpur|\bKL\b|klcc|bangsar|mont kiara)", re.I), "Kuala Lumpur", "MY"),
    (re.compile(r"\b(petaling jaya|\bPJ\b)", re.I), "Petaling Jaya", "MY"),
    (re.compile(r"\bpenang\b", re.I), "Penang", "MY"),
    (re.compile(r"\bcyberjaya\b", re.I), "Cyberjaya", "MY"),
    (re.compile(r"\bsingapore\b", re.I), "Singapore", "SG"),
    (re.compile(r"\bmalaysia\b", re.I), None, "MY"),
]
_COUNTRY_NAME = {"MY": "Malaysia", "SG": "Singapore"}


class Parsed(BaseModel):
    title: str = ""
    company: str = ""
    location: str = ""
    country: Country | None = None


def parse_text(text: str) -> Parsed:
    """Heuristic: the first role-like phrase is the title; the first place named near it is
    the location; 'About <Company>' names the company unless it's 'About the Client'."""
    head = text[:4000]
    m = _ROLE.search(head)
    title = ""
    if m:
        title = re.sub(r"\s+", " ", m.group(1)).strip()
        title = title[0].upper() + title[1:]
        title = re.sub(r"\b(of|and)\b", lambda x: x.group(1).lower(), title.title(), flags=re.I)
    window = head[max(0, (m.start() if m else 0) - 300) : (m.end() if m else 0) + 300] or head
    city, country = "", None
    for rx, c, cc in _PLACES:
        if rx.search(window) or rx.search(head):
            city, country = c or "", cc
            break
    company = ""
    cm = re.search(r"About\s+([A-Z][\w&.\- ]{1,40}?)(?:\s*$|\n|[:.])", head, re.M)
    if cm and cm.group(1).strip().lower() not in {
        "the client",
        "the role",
        "the job",
        "us",
        "the team",
    }:
        company = cm.group(1).strip()
    loc = ", ".join(x for x in (city, _COUNTRY_NAME.get(country or "", "")) if x)
    return Parsed(
        title=title, company=company, location=loc, country=Country(country) if country else None
    )


# ---- "Add to JobRadar" button: what you were looking at on a job site ----
# The bookmark button sends the page title, link and visible text from your own browser.
# Page titles name the job far more reliably than the body, so they're read first.

_PAGE_TITLES = [
    # "Acme hiring Head of Engineering in Kuala Lumpur, Malaysia | LinkedIn"
    re.compile(r"^(?P<company>.+?) hiring (?P<title>.+?) in (?P<loc>.+?) \| LinkedIn$", re.I),
    # "Head of Engineering | Acme | LinkedIn"
    re.compile(r"^(?P<title>.+?) \| (?P<company>.+?) \| LinkedIn$", re.I),
    # "Head of Engineering Job in Kuala Lumpur, Selangor - Jobstreet"
    re.compile(r"^(?P<title>.+?) Job in (?P<loc>.+?) - Jobstreet\b.*$", re.I),
    # "Head of Engineering at Acme - Careers" / "Head of Engineering at Acme | Greenhouse"
    re.compile(r"^(?P<title>.+?) at (?P<company>[^|]+?)(?: [|\-\u2013] .*)?$", re.I),
]
_COUNT = re.compile(r"^\(\d+\+?\)\s*")  # "(3) " unread-notification prefix
_STARTS = ("About the job", "Job description", "Job Description", "Job summary")
_ENDS = (
    "Set alert for similar jobs",
    "Report this job",
    "People also viewed",
    "Similar jobs",
    "More jobs like this",
    "Show more jobs",
)


def clean_page_text(text: str) -> str:
    """A job page's visible text, without the site's menus before and after the post."""
    text = text.replace("\r", "")
    starts = [i for i in (text.find(m) for m in _STARTS) if i >= 0]
    start = min(starts) if starts else 0
    ends = [i for i in (text.find(m, start + 1) for m in _ENDS) if i > start]
    end = min(ends) if ends else len(text)
    out = re.sub(r"\n{3,}", "\n\n", text[start:end]).strip()
    return out if len(out) >= 200 else text.strip()  # too little left: keep everything


def _place(loc: str) -> tuple[str, Country | None]:
    for rx, city, cc in _PLACES:
        if rx.search(loc):
            return (city or loc.split(",")[0].strip()), Country(cc)
    return loc.split(",")[0].strip(), None


def parse_page(page_title: str, url: str, text: str) -> tuple[Parsed, str]:
    """Title, company and location from a job page, plus its cleaned text."""
    body = clean_page_text(text)
    guess = parse_text(body)
    t = _COUNT.sub("", page_title.strip())
    for rx in _PAGE_TITLES:
        m = rx.match(t)
        if not m:
            continue
        g = m.groupdict()
        title = (g.get("title") or "").strip()
        if not _ROLE.search(title) and "linkedin" not in t.lower() and "jobstreet" not in t.lower():
            continue  # the generic "X at Y" pattern only counts when X reads like a role
        company = (g.get("company") or "").strip() or guess.company
        location, country = guess.location, guess.country
        if g.get("loc"):
            city, cc = _place(g["loc"])
            cname = _COUNTRY_NAME.get(cc.value if cc else "", "")
            location = ", ".join(dict.fromkeys(x for x in (city, cname) if x))  # no "SG, SG"
            country = cc or guess.country
        return Parsed(title=title, company=company, location=location, country=country), body
    return guess, body
