"""Shared domain models. Pure data — no business logic lives here."""

from __future__ import annotations

import hashlib
import re
from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field, computed_field


def utcnow() -> datetime:
    return datetime.now(UTC)


class Country(StrEnum):
    MY = "MY"
    SG = "SG"
    OTHER = "OTHER"


class Level(StrEnum):
    JUNIOR = "junior"
    MID = "mid"
    SENIOR = "senior"
    LEAD = "lead"
    STAFF = "staff"
    PRINCIPAL = "principal"
    MANAGER = "manager"
    SENIOR_MANAGER = "senior_manager"
    HEAD = "head"
    DIRECTOR = "director"
    VP = "vp"
    CXO = "cxo"
    UNKNOWN = "unknown"


class Track(StrEnum):
    IC = "ic"
    MANAGEMENT = "management"
    UNKNOWN = "unknown"


class WorkMode(StrEnum):
    ONSITE = "onsite"
    HYBRID = "hybrid"
    REMOTE = "remote"
    UNKNOWN = "unknown"


class SalaryPeriod(StrEnum):
    MONTHLY = "monthly"
    ANNUAL = "annual"


class SalarySource(StrEnum):
    LISTED = "listed"
    ESTIMATED = "estimated"


class Confidence(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class SalaryRange(BaseModel):
    """Salary normalised to a *monthly* figure in `currency`."""

    currency: str = Field(min_length=3, max_length=3)
    min: float | None = None
    max: float | None = None
    p50: float | None = None
    period: SalaryPeriod = SalaryPeriod.MONTHLY
    source: SalarySource = SalarySource.LISTED
    confidence: Confidence = Confidence.HIGH
    estimator: str | None = None  # impl_name@version when estimated
    # A market without its own salary data: estimated as `derived_from` (a country code)
    # pay times `derived_ratio`.
    derived_from: str | None = None
    derived_ratio: float | None = None
    # The same monthly range in the job's own currency (e.g. SGD for SG), for display.
    local_currency: str | None = None
    local_min: float | None = None
    local_max: float | None = None

    def monthly(self) -> SalaryRange:
        if self.period is SalaryPeriod.MONTHLY:
            return self
        f = 1 / 12
        return self.model_copy(
            update={
                "min": None if self.min is None else self.min * f,
                "max": None if self.max is None else self.max * f,
                "p50": None if self.p50 is None else self.p50 * f,
                "local_min": None if self.local_min is None else self.local_min * f,
                "local_max": None if self.local_max is None else self.local_max * f,
                "period": SalaryPeriod.MONTHLY,
            }
        )


class RawJob(BaseModel):
    """Job exactly as a source returned it (lightly typed)."""

    source: str
    external_id: str
    url: str
    title: str
    company: str
    location: str | None = None
    country_hint: Country | None = None
    description: str = ""
    salary_text: str | None = None
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    salary_period: SalaryPeriod | None = None
    employment_type: str | None = None
    remote_hint: bool | None = None
    posted_at: datetime | None = None
    fetched_at: datetime = Field(default_factory=utcnow)
    payload: dict[str, Any] = Field(default_factory=dict)


_norm_re = re.compile(r"[^a-z0-9]+")


_legal_re = re.compile(
    r"\b(pte|ltd|limited|private|sdn|bhd|berhad|inc|incorporated|llc|corp|corporation|co|"
    r"company|plc|gmbh|holdings?|group|singapore|malaysia|asia|pacific|apac|technologies|"
    r"technology)\b"
)


def _norm(s: str) -> str:
    return _norm_re.sub(" ", s.lower()).strip()


#: Legal-entity names that differ from the brand (after suffixes are stripped). Government
#: boards (MyCareersFuture) list the entity; company boards list the brand. A wrong entry
#: can only merge jobs whose titles are near-identical (see jobradar_dedupe).
COMPANY_ALIASES: dict[str, str] = {
    "grabtaxi": "grab",
    "okbl": "okx",
    "foodpanda delivery hero": "foodpanda",
    "delivery hero": "foodpanda",
}


def company_key(name: str) -> str:
    """'XENDIT PTE. LTD.' and 'Xendit' -> 'xendit'; 'Grabtaxi Holdings' -> 'grab'.
    Used for dedupe across sources."""
    key = " ".join(_legal_re.sub(" ", _norm(name)).split()) or _norm(name)
    return COMPANY_ALIASES.get(key, key)


class Job(BaseModel):
    """Normalised, de-duplicated job used by every downstream module."""

    title: str
    company: str
    url: str
    country: Country = Country.OTHER
    city: str | None = None
    location: str | None = None  # as advertised, e.g. "Remote - APAC"
    work_mode: WorkMode = WorkMode.UNKNOWN
    description: str = ""
    employment_type: str | None = None
    level: Level = Level.UNKNOWN
    track: Track = Track.UNKNOWN
    title_family: str | None = None
    skills: list[str] = Field(default_factory=list)
    salary: SalaryRange | None = None  # as listed
    salary_estimate: SalaryRange | None = None  # from salary-estimator
    sources: list[str] = Field(default_factory=list)  # "source:external_id"
    posted_at: datetime | None = None
    first_seen: datetime = Field(default_factory=utcnow)
    last_seen: datetime = Field(default_factory=utcnow)
    active: bool = True
    closed_at: datetime | None = None  # when a crawl stopped finding it
    # the listed salary before its last change (None = it had none), and when it changed
    prev_salary: SalaryRange | None = None
    salary_changed_at: datetime | None = None
    # times it came back as a new posting: a new id on the same site, reopened after closing,
    # or its posting date moved forward by 2+ weeks (see JobRepo.upsert)
    reposts: int = 0
    valid_through: datetime | None = None  # the ad's closing date, when the source gives one

    @computed_field  # type: ignore[prop-decorator]
    @property
    def fingerprint(self) -> str:
        parts = [company_key(self.company), _norm(self.title), self.country, _norm(self.city or "")]
        key = "|".join(parts)
        return hashlib.sha1(key.encode()).hexdigest()[:16]

    def effective_salary(self, include_estimated: bool = True) -> SalaryRange | None:
        if self.salary is not None:
            return self.salary
        return self.salary_estimate if include_estimated else None


class SalaryPoint(BaseModel):
    """A salary you know first-hand (an offer, a recruiter's budget, a friend's pay slip).
    Used only to train the salary estimator; never shown as a job."""

    id: str
    title: str
    country: Country
    min: float | None = None
    max: float | None = None
    currency: str = Field(min_length=3, max_length=3)
    period: SalaryPeriod = SalaryPeriod.MONTHLY
    note: str = ""  # e.g. "offer from a KL fintech, Nov 2026"
    added_at: datetime = Field(default_factory=utcnow)


class Profile(BaseModel):
    """Candidate profile — derived from resume + config."""

    name: str | None = None
    headline: str | None = None
    current_title: str | None = None
    current_level: Level = Level.UNKNOWN
    years_experience: float | None = None
    skills: list[str] = Field(default_factory=list)
    summary: str = ""
    resume_text: str = ""


class FitScore(BaseModel):
    score: float = Field(ge=0, le=100)
    components: dict[str, float] = Field(default_factory=dict)
    reasons: list[str] = Field(default_factory=list)
    impl: str  # name@version
    # P(employer responds), from the configured ResponsePredictor; None if unavailable
    chance: float | None = Field(default=None, ge=0, le=1)
    matched: list[str] = Field(default_factory=list)  # job requirements your resume covers
    gaps: list[str] = Field(default_factory=list)  # job requirements it doesn't show
    role: dict[str, Any] | None = None  # resume vs JD role match (career-match RoleMatch)
    specialty: str | None = None  # the job's specialty (backend, qa_test, …), None = unclear
    hidden: str | None = None  # why your tuning hides this job; None = shown
    # who may apply, from the JD: {flag, label, quote} (career-match work_auth), None = no limit
    work_auth: dict[str, str] | None = None
    # dealbreakers found in the job: [{key, label, quote}] (career-match), whatever your choice
    dealbreakers: list[dict[str, str]] = Field(default_factory=list)


class TitleFit(BaseModel):
    """How well a resume fits a target title (career-match)."""

    title: str
    alt_titles: list[str] = Field(default_factory=list)
    level: Level
    track: Track
    score: float = Field(ge=0, le=100)
    reasons: list[str] = Field(default_factory=list)  # with quoted resume evidence
    gaps: list[str] = Field(default_factory=list)
    note: str | None = None  # e.g. "a step below your current level"
    open_jobs: int | None = None  # filled by the API from the job database
    impl: str = ""


class SearchQuery(BaseModel):
    title: str
    country: Country
    city: str | None = None
    remote: bool = False
    posted_within_days: int = 14


class ApplicationStatus(StrEnum):
    SAVED = "saved"
    APPLYING = "applying"
    APPLIED = "applied"
    SCREENING = "screening"
    INTERVIEWING = "interviewing"
    OFFER = "offer"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    GHOSTED = "ghosted"
    WITHDRAWN = "withdrawn"


class StatusTransition(BaseModel):
    from_status: ApplicationStatus | None
    to_status: ApplicationStatus
    at: datetime = Field(default_factory=utcnow)
    note: str | None = None


class Contact(BaseModel):
    """Someone you're talking to about an application (a recruiter, a hiring manager)."""

    name: str
    role: str = ""  # e.g. "Recruiter, Hays"
    email: str = ""
    phone: str = ""
    link: str = ""  # LinkedIn or similar


class LogEntry(BaseModel):
    """Something that happened: a call, an email, an interview, a note."""

    kind: Literal["call", "email", "interview", "note"] = "note"
    text: str = ""
    at: datetime = Field(default_factory=utcnow)  # when you logged it
    on: date | None = None  # when it happens / happened (e.g. the interview date)
    edited_at: datetime | None = None  # set when you change it later


class Application(BaseModel):
    id: str
    job_fingerprint: str
    status: ApplicationStatus = ApplicationStatus.SAVED
    history: list[StatusTransition] = Field(default_factory=list)
    notes: str = ""
    created_at: datetime = Field(default_factory=utcnow)
    contacts: list[Contact] = Field(default_factory=list)
    log: list[LogEntry] = Field(default_factory=list)
    follow_up_on: date | None = None  # remind me to follow up on this day


class Urgency(BaseModel):
    """ "Hard to fill": reposted, or open far longer than usual. A sign the company is
    struggling to hire, which is worth asking about and gives you room on salary."""

    reposts: int
    open_weeks: int
    usual_weeks: int | None = None  # how long the company's (or market's) jobs are usually open
    label: str  # "Reposted 3x, open 14 weeks (usually 4)"


URGENT_REPOSTS = 2
URGENT_WEEKS = 8  # open at least this long ...
URGENT_FACTOR = 2.0  # ... and at least twice as long as usual


def _aware(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def open_since(job: Job) -> datetime:
    """The earliest sign of the posting: its posting date, or when JobRadar first saw it."""
    times = [_aware(job.first_seen)] + ([_aware(job.posted_at)] if job.posted_at else [])
    return min(times)


def weeks_open(since: datetime, now: datetime) -> int:
    return max(0, (_aware(now) - _aware(since)).days // 7)


def is_urgent(reposts: int, weeks: int, usual_weeks: float | None) -> bool:
    """Some companies keep every role open for months (evergreen pipelines); for them a long
    opening is normal. So "open long" counts only against what's usual there."""
    long_open = weeks >= URGENT_WEEKS and (
        usual_weeks is None or weeks >= URGENT_FACTOR * usual_weeks
    )
    return reposts >= URGENT_REPOSTS or long_open


def urgency(job: Job, now: datetime, usual_weeks: float | None = None) -> Urgency | None:
    weeks = weeks_open(open_since(job), now)
    if not is_urgent(job.reposts, weeks, usual_weeks):
        return None
    parts = []
    if job.reposts >= 1:
        parts.append(f"reposted {job.reposts}\u00d7")
    if weeks >= 1:
        usual = f" (usually {round(usual_weeks)})" if usual_weeks is not None else ""
        parts.append(f"open {weeks} week{'s' if weeks != 1 else ''}{usual}")
    label = ", ".join(parts)
    return Urgency(
        reposts=job.reposts,
        open_weeks=weeks,
        usual_weeks=round(usual_weeks) if usual_weeks is not None else None,
        label=label[:1].upper() + label[1:],
    )


class Ghost(BaseModel):
    """ "May not be active": signs a posting may be stale or a standing ad rather than a role
    being filled now. Never hides a job; it's a label with its reasons."""

    reasons: list[str]
    label: str = "May not be active"


GHOST_DAYS = 90  # open this long ...
GHOST_REPOSTS = 3  # ... or reposted this often
GHOST_QUIET_DAYS = 60  # the company posted nothing new for this long
GHOST_MIN_SIGNALS = 2
GHOST_LONG_DAYS = 180  # open half a year: enough on its own (often a standing ad)


def _generic(job: Job) -> bool:
    """No pay, and an ad that says little that's specific: few skills, short text."""
    return job.salary is None and len(job.skills) <= 2 and len(job.description) < 1500


def ghost(job: Job, now: datetime, company_last_new: datetime | None = None) -> Ghost | None:
    """Two or more of: open 90+ days, reposted 3+ times, no pay with a generic ad, the
    company hasn't posted anything new in 60+ days, or its closing date has passed. Open
    180+ days counts on its own: a role that stays up half a year is often a standing ad."""
    days = (_aware(now) - open_since(job)).days
    reasons = []
    if days >= GHOST_DAYS:
        reasons.append(f"open {days // 7} weeks")
    if job.reposts >= GHOST_REPOSTS:
        reasons.append(f"reposted {job.reposts}\u00d7")
    if _generic(job):
        reasons.append("no pay listed and a generic description")
    if company_last_new is not None and days >= GHOST_QUIET_DAYS:
        quiet = (_aware(now) - _aware(company_last_new)).days
        if quiet >= GHOST_QUIET_DAYS:
            reasons.append(f"the company hasn't posted a new job in {quiet // 7} weeks")
    if job.valid_through is not None and _aware(job.valid_through) < _aware(now):
        reasons.append(f"its closing date passed ({job.valid_through:%d %b})")
    if len(reasons) >= GHOST_MIN_SIGNALS or days >= GHOST_LONG_DAYS:
        return Ghost(reasons=reasons)
    return None


def usual_open_weeks(rows: list[tuple[str, datetime]], now: datetime) -> dict[str, float]:
    """Median weeks open per company key, from (company key, open since) of active jobs.
    Companies with fewer than 3 jobs get the market's median; key "" is the market."""
    from statistics import median

    by: dict[str, list[int]] = {}
    for key, since in rows:
        by.setdefault(key, []).append(weeks_open(since, now))
    every = [w for ws in by.values() for w in ws]
    market = float(median(every)) if every else 0.0
    out = {k: float(median(ws)) if len(ws) >= 3 else market for k, ws in by.items()}
    out[""] = market
    return out
