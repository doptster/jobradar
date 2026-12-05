from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from jobradar_analytics import JobRef, SalaryChange
from jobradar_core.fx import convert
from jobradar_core.models import Country, Level, utcnow
from jobradar_orchestrator.manual import (
    BoardHit,
    Diagnosis,
    Parsed,
    diagnose,
    manual_raw,
    parse_page,
    parse_text,
)
from jobradar_storage import ApplicationRepo, DocumentRepo, FitScoreRepo, JobFilter, JobRepo
from pydantic import BaseModel, Field

from ..deps import ConfigDep, LLMDep, SessionDep, fit_impl
from ..schemas import JobOut, JobPage, with_urgency
from .boards import refresh_boards

router = APIRouter(prefix="/jobs", tags=["jobs"])


class Filters(BaseModel):
    """The Jobs page filters, shared by the list and Apply now."""

    q: str | None = None
    country: list[Country] | None = None
    level: list[Level] | None = None
    min_salary: float | None = None
    salary_currency: str | None = None  # currency of min/max_salary; default: yours
    max_salary: float | None = None
    include_estimated: bool | None = None
    include_unknown: bool | None = None
    min_fit: float | None = None
    show_hidden: bool = False
    new_since: datetime | None = None  # only jobs first found after this (your last visit)
    hard_to_fill: bool = False  # reposted 2+ times or open 6+ weeks
    ghost: Literal["hide", "only"] | None = None  # jobs that may not be active

    def to_filter(self, cfg: ConfigDep, **kw: Any) -> JobFilter:
        sp = cfg.search.salary

        def mine(v: float | None) -> float | None:  # into your currency
            try:
                return convert(v, self.salary_currency or sp.currency, sp.currency)
            except KeyError:
                return v

        return JobFilter(
            q=self.q,
            countries=self.country,
            levels=self.level,
            min_salary=mine(self.min_salary),
            max_salary=mine(self.max_salary),
            include_estimated=sp.include_estimated
            if self.include_estimated is None
            else self.include_estimated,
            include_unknown=sp.include_unknown
            if self.include_unknown is None
            else self.include_unknown,
            min_fit=self.min_fit,
            fit_impl=fit_impl(cfg),
            show_hidden=self.show_hidden,
            seen_after=self.new_since,
            hard_to_fill=self.hard_to_fill,
            ghost=self.ghost,
            **kw,
        )


def _filters(
    q: str | None = None,
    country: Annotated[list[Country] | None, Query()] = None,
    level: Annotated[list[Level] | None, Query()] = None,
    min_salary: float | None = None,
    salary_currency: str | None = None,
    max_salary: float | None = None,
    include_estimated: bool | None = None,
    include_unknown: bool | None = None,
    min_fit: float | None = None,
    show_hidden: bool = False,
    new_since: datetime | None = None,
    hard_to_fill: bool = False,
    ghost: Literal["hide", "only"] | None = None,
) -> Filters:
    return Filters(
        q=q,
        country=country,
        level=level,
        min_salary=min_salary,
        salary_currency=salary_currency,
        max_salary=max_salary,
        include_estimated=include_estimated,
        include_unknown=include_unknown,
        min_fit=min_fit,
        show_hidden=show_hidden,
        new_since=new_since,
        hard_to_fill=hard_to_fill,
        ghost=ghost,
    )


FiltersDep = Annotated[Filters, Depends(_filters)]


@router.get("", response_model=JobPage)
def list_jobs(
    s: SessionDep,
    cfg: ConfigDep,
    f: FiltersDep,
    sort: Literal["fit", "chance", "recent", "salary"] = "fit",
    limit: int = Query(50, le=200),
    offset: int = 0,
) -> JobPage:
    items, total = JobRepo(s).search_scored(f.to_filter(cfg, sort=sort, limit=limit, offset=offset))
    impl = fit_impl(cfg)
    hidden = FitScoreRepo(s).hidden_count(impl) if impl else 0
    apps = {a.job_fingerprint: a for a in ApplicationRepo(s).list()}
    usual = JobRepo(s).usual_weeks(utcnow())
    last_new = JobRepo(s).company_last_new()
    out = []
    for it in items:
        a = apps.get(it.job.fingerprint)
        out.append(
            with_urgency(
                JobOut.model_validate(
                    {
                        **it.job.model_dump(),
                        "fit": it.fit,
                        "application_id": a.id if a else None,
                        "application_status": a.status if a else None,
                    }
                ),
                usual,
                last_new,
            )
        )
    return JobPage(items=out, total=total, hidden=hidden)


class TopPick(BaseModel):
    job: JobOut
    why: str


@router.get("/top-picks", response_model=list[TopPick])
def top_picks_route(s: SessionDep, cfg: ConfigDep, f: FiltersDep) -> list[TopPick]:
    """The few jobs worth applying to now (search.top_picks), within the Jobs page filters."""
    from jobradar_analytics import top_picks

    rule = cfg.search.top_picks.min_fit
    f = f.model_copy(update={"min_fit": max(rule, f.min_fit or 0), "show_hidden": False})
    items, _ = JobRepo(s).search_scored(f.to_filter(cfg, sort="fit", limit=500))
    tracked = {a.job_fingerprint for a in ApplicationRepo(s).list()}
    picks = top_picks([(i.job, i.fit) for i in items], cfg.search, tracked)
    by_fp = {i.job.fingerprint: i for i in items}
    usual = JobRepo(s).usual_weeks(utcnow())
    last_new = JobRepo(s).company_last_new()
    return [
        TopPick(
            job=with_urgency(
                JobOut.model_validate(
                    {**by_fp[p.fingerprint].job.model_dump(), "fit": by_fp[p.fingerprint].fit}
                ),
                usual,
                last_new,
            ),
            why=p.why,
        )
        for p in picks
    ]


class WhatsNew(BaseModel):
    since: datetime
    new_matches: int  # jobs first found since then (not hidden by your tuning)
    new_strong: int  # …of those, at or above your Apply-now fit bar
    new_picks: list[TopPick]  # Apply-now picks that are new since then
    closed: list[JobRef]  # jobs on your board whose posting closed
    salaries: list[SalaryChange]  # listed salaries added or changed


@router.get("/summary", response_model=WhatsNew)
def whats_new(since: datetime, s: SessionDep, cfg: ConfigDep) -> WhatsNew:
    """What changed since your last visit."""
    from jobradar_analytics import closed_saved, salary_changes

    if since.tzinfo is None:
        since = since.replace(tzinfo=UTC)
    repo = JobRepo(s)
    new = Filters(new_since=since)
    _, n_new = repo.search_scored(new.to_filter(cfg, limit=1))
    bar = cfg.search.top_picks.min_fit
    _, n_strong = repo.search_scored(
        new.model_copy(update={"min_fit": bar}).to_filter(cfg, limit=1)
    )
    picks = [
        p
        for p in top_picks_route(s, cfg, Filters())
        if p.job.first_seen.replace(tzinfo=p.job.first_seen.tzinfo or UTC) > since
    ]
    apps = ApplicationRepo(s).list()
    tracked = repo.get_many([a.job_fingerprint for a in apps])
    return WhatsNew(
        since=since,
        new_matches=n_new,
        new_strong=n_strong,
        new_picks=picks,
        closed=closed_saved(apps, tracked, since),
        salaries=salary_changes(repo.all(), since),
    )


@router.get("/{fingerprint}", response_model=JobOut)
def get_job(fingerprint: str, s: SessionDep, cfg: ConfigDep) -> JobOut:
    job = JobRepo(s).get(fingerprint)
    if job is None:
        raise HTTPException(404, "job not found")
    impl = fit_impl(cfg)
    fit = FitScoreRepo(s).get(fingerprint, impl) if impl else None
    a = ApplicationRepo(s).for_job(fingerprint)
    out = JobOut.model_validate(
        {
            **job.model_dump(),
            "fit": fit,
            "application_id": a.id if a else None,
            "application_status": a.status if a else None,
        }
    )
    repo = JobRepo(s)
    return with_urgency(out, repo.usual_weeks(utcnow()), repo.company_last_new())


# ---- jobs you add yourself (recruiter DMs, links), and why the crawl missed them ----


class ParseIn(BaseModel):
    text: str


class CaptureIn(BaseModel):
    """What the "Add to JobRadar" button read from the page you were viewing."""

    page_title: str = Field(default="", max_length=500)
    url: str = Field(default="", max_length=2000)
    text: str = Field(max_length=40_000)


class CaptureOut(Parsed):
    description: str
    url: str


class ManualIn(BaseModel):
    title: str
    description: str
    company: str = ""
    url: str = ""
    location: str = ""
    country: Country | None = None
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None


class ManualOut(BaseModel):
    fingerprint: str
    diagnosis: Diagnosis


PARSE_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["title", "company", "location", "country"],
    "properties": {
        "title": {"type": "string"},
        "company": {"type": "string", "description": "employer; empty if a recruiter hides it"},
        "location": {"type": "string", "description": "city, country"},
        "country": {"type": "string", "enum": ["MY", "SG", "OTHER", ""]},
    },
}


@router.post("/manual/parse", response_model=Parsed)
def parse_manual(body: ParseIn, llm: LLMDep) -> Parsed:
    """Best guess at title, company and location from pasted job text (you can edit them).
    Uses the configured LLM when there is one, otherwise a simple heuristic."""
    guess = parse_text(body.text)
    if llm is None:
        return guess
    try:
        import json

        from jobradar_core.contracts import LLMMessage

        reply = llm.complete(
            [
                LLMMessage(
                    role="user",
                    content="From this job post, extract the job title, the employer (empty if a "
                    "recruiter doesn't name the client), the location and the country code.\n\n"
                    + body.text[:8000],
                )
            ],
            json_schema=PARSE_SCHEMA,
            max_tokens=400,
        )
        d = json.loads(reply)
        country = d.get("country") or None
        return Parsed(
            title=d.get("title") or guess.title,
            company=d.get("company") or "",
            location=d.get("location") or guess.location,
            country=Country(country) if country in {"MY", "SG", "OTHER"} else guess.country,
        )
    except Exception:  # the heuristic is always a fine fallback
        return guess


@router.post("/manual/capture", response_model=CaptureOut)
def capture(body: CaptureIn) -> CaptureOut:
    """Fill the Add-a-job form from a page you sent with the bookmark button. Nothing is
    saved until you press Add."""
    parsed, description = parse_page(body.page_title, body.url, body.text)
    return CaptureOut(**parsed.model_dump(), description=description, url=body.url.strip())


@router.post("/manual", response_model=ManualOut, status_code=201)
def add_manual(body: ManualIn, s: SessionDep, cfg: ConfigDep, bg: BackgroundTasks) -> ManualOut:
    """Add a job you found yourself. It's scored like any other job, and the reply says why
    the crawl didn't show it (and how to catch jobs like it next time)."""
    from jobradar_orchestrator import CrawlPipeline

    if not body.title.strip() or len(body.description.strip()) < 40:
        raise HTTPException(422, "add the job title and paste the job description")
    raw = manual_raw(**body.model_dump())
    pipe = CrawlPipeline(cfg, s)
    job, fit, in_list = pipe.ingest_manual(raw)
    diag = diagnose(cfg, job, fit, pipe.why_not(job), in_list)
    DocumentRepo(s).save("manual_diagnosis", diag.model_dump(), job_fingerprint=job.fingerprint)
    s.commit()
    bg.add_task(refresh_boards)
    return ManualOut(fingerprint=job.fingerprint, diagnosis=diag)


@router.get("/{fingerprint}/diagnosis", response_model=Diagnosis)
def get_diagnosis(fingerprint: str, s: SessionDep) -> Diagnosis:
    data = DocumentRepo(s).latest("manual_diagnosis", fingerprint)
    if data is None:
        raise HTTPException(404, "no diagnosis for this job")
    return Diagnosis.model_validate(data)


class SalaryIn(BaseModel):
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None


@router.patch("/{fingerprint}/salary", response_model=JobOut)
def set_manual_salary(fingerprint: str, body: SalaryIn, s: SessionDep, cfg: ConfigDep) -> JobOut:
    """Add, change or clear (all null) the monthly salary of a job you added yourself, e.g.
    after the recruiter tells you. The job is re-scored and its diagnosis refreshed."""
    from jobradar_orchestrator import CrawlPipeline

    if (body.salary_min is not None or body.salary_max is not None) and not body.salary_currency:
        raise HTTPException(422, "pick the salary's currency")
    pipe = CrawlPipeline(cfg, s)
    try:
        job, fit = pipe.update_manual_salary(
            fingerprint, body.salary_min, body.salary_max, body.salary_currency
        )
    except KeyError:
        raise HTTPException(404, "job not found") from None
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    docs = DocumentRepo(s)
    prev = docs.latest("manual_diagnosis", fingerprint)
    diag = diagnose(
        cfg, job, fit, pipe.why_not(job), bool(prev and prev.get("in_list")), probe=False
    )
    if prev and prev.get("board"):  # keep the board found when the job was added
        diag = diag.model_copy(update={"board": BoardHit.model_validate(prev["board"])})
    docs.save("manual_diagnosis", diag.model_dump(), job_fingerprint=fingerprint)
    s.commit()
    a = ApplicationRepo(s).for_job(fingerprint)
    return JobOut.model_validate(
        {
            **job.model_dump(),
            "fit": fit,
            "application_id": a.id if a else None,
            "application_status": a.status if a else None,
        }
    )
