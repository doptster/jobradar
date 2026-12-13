"""Interview prep: plans per interviewing application, weekly routine, bank, Q&A, dossier."""

from __future__ import annotations

import logging
import os
from datetime import date, timedelta
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import PlainTextResponse
from jobradar_core.events import StatusChanged, bus
from jobradar_core.models import ApplicationStatus, Level, Track, utcnow
from jobradar_llm import LLMError
from jobradar_orchestrator.companies import VisaSignal
from jobradar_prep import (
    DEFAULT_ROUTINE,
    QA,
    About,
    Band,
    BankItem,
    CallPrep,
    CodingRound,
    DesignRound,
    DesignSummary,
    Dossier,
    FollowUp,
    Grade,
    MockSession,
    PrepBrief,
    PrepPlan,
    ReviewLink,
    Reviews,
    RoutineSlot,
    about_company,
    band_for,
    build_dossier,
    build_plan,
    call_prep,
    coding_rubric,
    design_rubric,
    generate_questions,
    grade_answer,
    grade_problem,
    grade_stage,
    load_bank,
    make_grade,
    mock_rules,
    new_coding_round,
    new_round,
    new_session,
    prep_brief,
    record_attempt,
    review_links,
    summarise,
    summarise_reviews,
    task_ids,
    to_ics,
    weak_categories,
    weekly_routine,
)
from jobradar_prep import (
    Session as PrepSession,
)
from jobradar_resume import find_new_claims
from jobradar_storage import ApplicationRepo, DocumentRepo, FitScoreRepo, JobRepo
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..deps import ConfigDep, LLMDep, SessionDep, fit_impl, session_factory
from .documents import _skill_vocab

router = APIRouter(prefix="/prep", tags=["prep"])
log = logging.getLogger(__name__)


def _app_job(s: Session, app_id: str) -> tuple[Any, Any]:
    app = ApplicationRepo(s).get(app_id)
    job = JobRepo(s).get(app.job_fingerprint) if app else None
    if app is None or job is None:
        raise HTTPException(404, "application not found")
    return app, job


def create_plan(s: Session, app_id: str, interview: date | None = None) -> PrepPlan:
    _, job = _app_job(s, app_id)
    today = date.today()
    interview = interview or today + timedelta(days=14)
    plan = build_plan(
        band_for(job.level, job.track),
        interview,
        today,
        f"{job.title} at {job.company}",
        application_id=app_id,
        focus_skills=job.skills,
    )
    DocumentRepo(s).save(
        "prep_plan", plan.model_dump(mode="json"), job_fingerprint=app_id, impl="prep@0.1.0"
    )
    s.commit()
    return plan


def _on_interviewing(ev: StatusChanged) -> None:
    """Auto-create a 2-week plan the first time an application reaches Interviewing."""
    if ev.to_status is not ApplicationStatus.INTERVIEWING:
        return
    try:
        with session_factory()() as s:
            if DocumentRepo(s).latest("prep_plan", ev.application_id) is None:
                create_plan(s, ev.application_id)
    except Exception:  # never break the tracker over prep
        log.exception("could not create prep plan")


bus.subscribe(StatusChanged, _on_interviewing)


class PlanIn(BaseModel):
    interview_date: date | None = None


@router.post("/plan/{app_id}", response_model=PrepPlan)
def new_plan(app_id: str, body: PlanIn, s: SessionDep) -> PrepPlan:
    return create_plan(s, app_id, body.interview_date)


def _plan(s: Session, app_id: str) -> PrepPlan:
    data = DocumentRepo(s).latest("prep_plan", app_id)
    if data is None:
        raise HTTPException(404, "no plan yet")
    return PrepPlan.model_validate(data)


@router.get("/plan/{app_id}", response_model=PrepPlan)
def get_plan(app_id: str, s: SessionDep) -> PrepPlan:
    return _plan(s, app_id)


@router.get("/plan/{app_id}/ics", response_class=PlainTextResponse)
def plan_ics(app_id: str, s: SessionDep) -> PlainTextResponse:
    plan = _plan(s, app_id)
    return PlainTextResponse(
        to_ics(plan.sessions, f"Prep: {plan.title}"),
        media_type="text/calendar",
        headers={"Content-Disposition": 'attachment; filename="prep.ics"'},
    )


class Progress(BaseModel):
    done: bool
    rating: int | None = None  # 1 hard, 2 ok, 3 easy


def _log_history(s: Session, item_id: str | None, rating: int | None) -> None:
    if not item_id:
        return
    docs = DocumentRepo(s)
    state = docs.latest("prep_state") or {"history": {}}
    state["history"][item_id] = [date.today().isoformat(), rating]
    docs.save("prep_state", state)


@router.post("/plan/{app_id}/sessions/{idx}", response_model=PrepPlan)
def mark(app_id: str, idx: int, body: Progress, s: SessionDep) -> PrepPlan:
    plan = _plan(s, app_id)
    if not 0 <= idx < len(plan.sessions):
        raise HTTPException(404, "no such session")
    sess = plan.sessions[idx]
    sess.done, sess.rating = body.done, body.rating
    if body.done:
        _log_history(s, sess.item_id, body.rating)
    DocumentRepo(s).save("prep_plan", plan.model_dump(mode="json"), job_fingerprint=app_id)
    s.commit()
    return plan


class Routine(BaseModel):
    slots: list[RoutineSlot]
    week_start: date
    sessions: list[PrepSession]
    focus: list[str] = []  # categories your mock-interview answers were weakest in


def _band(cfg: Any) -> Band:
    lvl = cfg.profile.current_level
    targets = cfg.search.levels
    if targets:  # prepare for the most senior level you're targeting
        order = list(Level)
        lvl = max(targets, key=order.index)
    track = (
        Track.MANAGEMENT
        if lvl in {Level.MANAGER, Level.SENIOR_MANAGER, Level.HEAD, Level.DIRECTOR, Level.VP}
        else Track.IC
    )
    return band_for(lvl, track)


@router.get("/routine", response_model=Routine)
def routine(s: SessionDep, cfg: ConfigDep) -> Routine:
    docs = DocumentRepo(s)
    slots = [
        RoutineSlot.model_validate(x) for x in (docs.latest("prep_routine") or {}).get("slots", [])
    ] or DEFAULT_ROUTINE
    hist = {
        k: (date.fromisoformat(v[0]), v[1])
        for k, v in (docs.latest("prep_state") or {}).get("history", {}).items()
    }
    today = date.today()
    week = today - timedelta(days=today.weekday())
    mocks = [MockSession.model_validate(d) for d in docs.latest_each(MOCK)]
    return Routine(
        slots=slots,
        week_start=week,
        sessions=weekly_routine(_band(cfg), week, slots, hist),
        focus=list(weak_categories(mocks)),
    )


@router.put("/routine", response_model=Routine)
def set_routine(body: list[RoutineSlot], s: SessionDep, cfg: ConfigDep) -> Routine:
    DocumentRepo(s).save("prep_routine", {"slots": [x.model_dump() for x in body]})
    s.commit()
    return routine(s, cfg)


class Done(BaseModel):
    item_id: str
    rating: int | None = None


@router.post("/routine/done")
def routine_done(body: Done, s: SessionDep) -> dict[str, str]:
    _log_history(s, body.item_id, body.rating)
    s.commit()
    return {"status": "logged"}


@router.get("/bank", response_model=list[BankItem])
def bank(category: str | None = None, band: str | None = None) -> list[BankItem]:
    return [
        i
        for i in load_bank()
        if (not category or i.category == category) and (not band or band in i.levels)
    ]


class Overview(BaseModel):
    application_id: str
    title: str
    company: str
    status: ApplicationStatus
    has_plan: bool
    interview_date: date | None
    done: int
    total: int


@router.get("/overview", response_model=list[Overview])
def overview(s: SessionDep) -> list[Overview]:
    out = []
    active = {ApplicationStatus.SCREENING, ApplicationStatus.INTERVIEWING, ApplicationStatus.OFFER}
    for a in ApplicationRepo(s).list():
        if a.status not in active:
            continue
        job = JobRepo(s).get(a.job_fingerprint)
        data = DocumentRepo(s).latest("prep_plan", a.id)
        plan = PrepPlan.model_validate(data) if data else None
        out.append(
            Overview(
                application_id=a.id,
                title=job.title if job else "?",
                company=job.company if job else "?",
                status=a.status,
                has_plan=plan is not None,
                interview_date=plan.interview_date if plan else None,
                done=sum(x.done for x in plan.sessions) if plan else 0,
                total=len(plan.sessions) if plan else 0,
            )
        )
    return out


@router.post("/questions/{app_id}", response_model=list[QA])
def questions(app_id: str, s: SessionDep, llm: LLMDep) -> list[QA]:
    if llm is None:
        raise HTTPException(503, "add an LLM key to generate questions")
    _, job = _app_job(s, app_id)
    resume = DocumentRepo(s).latest("resume") or {}
    try:
        qs = generate_questions(llm, job, band_for(job.level, job.track), resume.get("text", ""))
    except (LLMError, ValueError) as e:
        raise HTTPException(502, f"LLM failed: {e}") from e
    DocumentRepo(s).save(
        "prep_questions", {"items": [q.model_dump() for q in qs]}, job_fingerprint=app_id
    )
    s.commit()
    return qs


@router.get("/questions/{app_id}", response_model=list[QA])
def get_questions(app_id: str, s: SessionDep) -> list[QA]:
    data = DocumentRepo(s).latest("prep_questions", app_id) or {"items": []}
    return [QA.model_validate(x) for x in data["items"]]


@router.post("/dossier/{app_id}", response_model=Dossier)
def dossier(app_id: str, s: SessionDep, cfg: ConfigDep, llm: LLMDep) -> Dossier:
    _, job = _app_job(s, app_id)
    client = None
    if cfg.llm.provider == "claude" and os.environ.get(cfg.llm.api_key_env):
        import anthropic

        client = anthropic.Anthropic()
    if client is None and llm is None:
        raise HTTPException(503, "add an LLM key to build a dossier")
    try:
        d = build_dossier(job, client=client, llm=llm, model=cfg.llm.model or "claude-opus-5-5")
    except Exception as e:
        raise HTTPException(502, f"dossier failed: {e}") from e
    DocumentRepo(s).save(
        "prep_dossier", {**d.model_dump(), "at": utcnow().isoformat()}, job_fingerprint=app_id
    )
    s.commit()
    return d


@router.get("/dossier/{app_id}", response_model=Dossier)
def get_dossier(app_id: str, s: SessionDep) -> Dossier:
    data = DocumentRepo(s).latest("prep_dossier", app_id)
    if data is None:
        raise HTTPException(404, "no dossier yet")
    return Dossier.model_validate(data)


# ---- per job: what to prepare, and what employees say about the company ----


@router.get("/brief/{fingerprint}", response_model=PrepBrief)
def brief(fingerprint: str, s: SessionDep, cfg: ConfigDep) -> PrepBrief:
    """What to prepare for this job: the loop at its level, the JD's themes, the stories
    your resume doesn't show yet, skills to brush up, and practice items."""
    from jobradar_storage import FitScoreRepo

    from ..deps import fit_impl

    job = JobRepo(s).get(fingerprint)
    if job is None:
        raise HTTPException(404, "job not found")
    impl = fit_impl(cfg)
    return prep_brief(job, FitScoreRepo(s).get(fingerprint, impl) if impl else None)


class ReviewsOut(BaseModel):
    company: str
    links: list[ReviewLink]
    reviews: Reviews | None  # last summary, if you asked for one
    at: str | None = None
    can_search: bool  # a Claude key is set (web search)


def _company_key(company: str) -> str:
    import hashlib

    return "co" + hashlib.sha1(company.strip().lower().encode()).hexdigest()[:30]


def _search_client(cfg: Any) -> Any:
    if cfg.llm.provider == "claude" and os.environ.get(cfg.llm.api_key_env):
        import anthropic

        return anthropic.Anthropic()
    return None


@router.get("/reviews", response_model=ReviewsOut)
def get_reviews(company: str, s: SessionDep, cfg: ConfigDep) -> ReviewsOut:
    data = DocumentRepo(s).latest("company_reviews", _company_key(company))
    return ReviewsOut(
        company=company,
        links=review_links(company),
        reviews=Reviews.model_validate(data["reviews"]) if data else None,
        at=data.get("at") if data else None,
        can_search=_search_client(cfg) is not None,
    )


@router.post("/reviews", response_model=ReviewsOut)
def search_reviews(
    company: str, s: SessionDep, cfg: ConfigDep, country: str | None = None
) -> ReviewsOut:
    """Summarise employee reviews with Claude web search (on demand; costs one search run)."""
    client = _search_client(cfg)
    if client is None:
        raise HTTPException(503, "add a Claude API key to summarise reviews")
    try:
        r = summarise_reviews(company, client, cfg.llm.model or "claude-opus-5-5", country)
    except Exception as e:
        raise HTTPException(502, f"review search failed: {e}") from e
    at = utcnow().isoformat()
    DocumentRepo(s).save(
        "company_reviews",
        {"reviews": r.model_dump(), "at": at},
        job_fingerprint=_company_key(company),
    )
    s.commit()
    return ReviewsOut(
        company=company, links=review_links(company), reviews=r, at=at, can_search=True
    )


# ---- about the company: what JobRadar knows, plus a web summary on request ----


class Known(BaseModel):
    """What JobRadar can say from the jobs it has stored, with no key."""

    key: str
    open_jobs: int
    closed: int
    countries: list[str]
    domains: list[str]
    hard_to_fill: int
    visa: list[VisaSignal]
    visa_of: int
    watched: bool
    applications: int


class AboutOut(BaseModel):
    company: str
    recruiter: bool  # posted by a recruiter for a client it doesn't name: nothing to look up
    known: Known | None
    about: About | None  # last web summary, if you asked for one
    at: str | None = None
    can_search: bool


def _known(s: Session, cfg: Any, company: str) -> Known | None:
    from jobradar_core.models import company_key
    from jobradar_orchestrator.companies import company_view
    from jobradar_orchestrator.manual import watched_companies

    key = company_key(company)
    view = company_view(key, JobRepo(s).all(), {}, watched_companies(cfg), utcnow())
    if view is None:
        return None
    from jobradar_career_match.rules import load_rules

    labels = {k: str(v.get("label", k)) for k, v in load_rules().get("domains", {}).items()}
    fps = set(view.open_jobs)
    mine = {j.fingerprint for j in JobRepo(s).all() if company_key(j.company) == key}
    return Known(
        key=key,
        open_jobs=len(fps),
        closed=view.closed,
        countries=view.countries,
        domains=[labels.get(d, d.replace("_", " ")) for d in view.domains],
        hard_to_fill=view.hard_to_fill,
        visa=view.visa,
        visa_of=view.visa_of,
        watched=view.watched,
        applications=sum(1 for a in ApplicationRepo(s).list() if a.job_fingerprint in mine),
    )


def _about_out(s: Session, cfg: Any, company: str, fp: str | None) -> AboutOut:
    from jobradar_orchestrator.manual import is_recruiter

    job = JobRepo(s).get(fp) if fp else None
    data = DocumentRepo(s).latest("company_about", _company_key(company))
    return AboutOut(
        company=company,
        recruiter=bool(job and is_recruiter(job)),
        known=_known(s, cfg, company),
        about=About.model_validate(data["about"]) if data else None,
        at=data.get("at") if data else None,
        can_search=_search_client(cfg) is not None,
    )


@router.get("/about", response_model=AboutOut)
def get_about(company: str, s: SessionDep, cfg: ConfigDep, fp: str | None = None) -> AboutOut:
    """`fp`: the job you're looking at, so recruiter posts can say there's no company to
    look up."""
    return _about_out(s, cfg, company, fp)


@router.post("/about", response_model=AboutOut)
def search_about(
    company: str,
    s: SessionDep,
    cfg: ConfigDep,
    country: str | None = None,
    fp: str | None = None,
) -> AboutOut:
    """Build the company summary with Claude web search (on demand; one search run)."""
    client = _search_client(cfg)
    if client is None:
        raise HTTPException(503, "add a Claude API key to look the company up")
    out = _about_out(s, cfg, company, fp)
    if out.recruiter:
        raise HTTPException(422, "this job is posted by a recruiter; the client isn't named")
    try:
        a = about_company(company, client, cfg.llm.model or "claude-opus-5-5", country)
    except Exception as e:
        raise HTTPException(502, f"company search failed: {e}") from e
    at = utcnow().isoformat()
    DocumentRepo(s).save(
        "company_about", {"about": a.model_dump(), "at": at}, job_fingerprint=_company_key(company)
    )
    s.commit()
    return out.model_copy(update={"about": a, "at": at})


# ---- before the recruiter call: questions, salary anchor, notes ----


class NotesIn(BaseModel):
    text: str


def _market_band(s: Session, country: str, level: str) -> tuple[float, float, float] | None:
    from jobradar_analytics import market_report

    key = f"{country} · {level}"
    band = next((b for b in market_report(JobRepo(s).all()).salary_bands if b.key == key), None)
    return (band.p25, band.p50, band.p75) if band else None


@router.get("/call/{fingerprint}", response_model=CallPrep)
def call_prep_route(fingerprint: str, s: SessionDep, cfg: ConfigDep) -> CallPrep:
    """What to ask the recruiter, a salary range to give, and your call notes."""
    from jobradar_orchestrator.manual import is_recruiter
    from jobradar_storage import FitScoreRepo

    from ..deps import fit_impl

    job = JobRepo(s).get(fingerprint)
    if job is None:
        raise HTTPException(404, "job not found")
    impl = fit_impl(cfg)
    fit = FitScoreRepo(s).get(fingerprint, impl) if impl else None
    notes = DocumentRepo(s).latest("call_notes", fingerprint) or {}
    return call_prep(
        job,
        fit,
        recruiter=is_recruiter(job),
        needs_visa_for=[c.value for c in cfg.tuning.needs_visa_for],
        floor_mine=cfg.search.salary.floor(job.country.value),
        my_currency=cfg.search.salary.currency,
        market_band=_market_band(s, job.country.value, job.level.value),
        notes=notes.get("text", ""),
        notes_updated=notes.get("at"),
        usual_weeks=_usual_weeks(s, job.company),
    )


def _usual_weeks(s: SessionDep, company: str) -> float | None:
    from jobradar_core.models import company_key, utcnow

    usual = JobRepo(s).usual_weeks(utcnow())
    return usual.get(company_key(company), usual.get(""))


@router.put("/call/{fingerprint}/notes")
def save_call_notes(fingerprint: str, body: NotesIn, s: SessionDep) -> dict[str, str]:
    if JobRepo(s).get(fingerprint) is None:
        raise HTTPException(404, "job not found")
    at = utcnow().isoformat()
    DocumentRepo(s).save(
        "call_notes", {"text": body.text[:20000], "at": at}, job_fingerprint=fingerprint
    )
    s.commit()
    return {"at": at}


# ---- mock interview ------------------------------------------------------------------------
MOCK = "mock_session"


def _mock(s: Session, app_id: str) -> MockSession | None:
    d = DocumentRepo(s).latest(MOCK, app_id)
    return MockSession.model_validate(d) if d else None


@router.get("/mock/{app_id}", response_model=MockSession)
def get_mock(app_id: str, s: SessionDep) -> MockSession:
    m = _mock(s, app_id)
    if m is None:
        raise HTTPException(404, "no mock interview yet")
    return m


class Rubric(BaseModel):
    """How mock answers are graded, for a grader outside JobRadar (Claude Desktop via MCP)."""

    rubric: dict[str, str]
    scale: str
    weak_score: int
    stronger_answer: str
    follow_ups: int  # follow-ups to ask per question before grading
    probes: dict[str, list[str]]  # example follow-ups by question category


@router.get("/rubric", response_model=Rubric)
def mock_rubric() -> Rubric:
    r = mock_rules()
    return Rubric(
        follow_ups=int(r["follow_ups"]["max"]),
        probes={str(k): [str(x) for x in v] for k, v in r["follow_ups"]["probes"].items()},
        rubric={str(k): str(v) for k, v in r["rubric"].items()},
        scale="1-5 overall; 3 = acceptable for the role's level, 5 = would clearly pass.",
        weak_score=int(r["weak_score"]),
        stronger_answer=(
            "At most 180 words, using only facts from the candidate's resume and their answer. "
            "Never invent numbers, employers, systems, people or outcomes; where a detail is "
            "missing write [add: what kind of detail]. A rewrite that adds facts is dropped."
        ),
    )


@router.post("/mock/{app_id}", response_model=MockSession, status_code=201)
def start_mock(
    app_id: str,
    s: SessionDep,
    cfg: ConfigDep,
    llm: LLMDep,
    grader: Literal["llm", "claude"] = "llm",
    focus: Literal["mixed", "resume"] = "mixed",
) -> MockSession:
    """A new 5-question mock interview for this application. `grader=claude`: Claude Desktop
    grades the answers (through the MCP server, on your Claude plan), so no LLM key is needed;
    otherwise grading needs one. `focus=resume`: every question digs into a line of your
    resume."""
    if llm is None and grader == "llm":
        raise HTTPException(503, "add an LLM key (ANTHROPIC_API_KEY in .env) to grade answers")
    _, job = _app_job(s, app_id)
    impl = fit_impl(cfg)
    fit = FitScoreRepo(s).get(job.fingerprint, impl) if impl else None
    resume = (DocumentRepo(s).latest("resume") or {}).get("text", "")
    m = new_session(
        app_id, job, fit.role if fit else None, fit.gaps if fit else None, resume, focus
    )
    DocumentRepo(s).save(MOCK, m.model_dump(mode="json"), job_fingerprint=app_id, impl=m.impl)
    s.commit()
    return m


class AnswerIn(BaseModel):
    index: int
    answer: str


@router.post("/mock/{app_id}/answer", response_model=Grade)
def answer_mock(app_id: str, body: AnswerIn, s: SessionDep, llm: LLMDep) -> Grade:
    if llm is None:
        raise HTTPException(503, "add an LLM key (ANTHROPIC_API_KEY in .env) to grade answers")
    m = _mock(s, app_id)
    if m is None or not 0 <= body.index < len(m.questions):
        raise HTTPException(404, "no such question")
    if not body.answer.strip():
        raise HTTPException(422, "write an answer first")
    _, job = _app_job(s, app_id)
    resume = (DocumentRepo(s).latest("resume") or {}).get("text", "")
    try:
        g = grade_answer(
            llm, job, m.questions[body.index], body.answer, resume, find_new_claims, _skill_vocab()
        )
    except (LLMError, ValueError) as e:
        raise HTTPException(502, f"LLM failed: {e}") from e
    m.grades[body.index] = g
    DocumentRepo(s).save(MOCK, m.model_dump(mode="json"), job_fingerprint=app_id, impl=m.impl)
    s.commit()
    return g


class GradeIn(BaseModel):
    """A grade made outside JobRadar (Claude Desktop through the MCP server)."""

    index: int
    answer: str
    score: int
    worked: list[str] = []
    missing: list[str] = []
    stronger: str | None = None
    follow_ups: list[FollowUp] = []


@router.post("/mock/{app_id}/grade", response_model=Grade)
def save_mock_grade(app_id: str, body: GradeIn, s: SessionDep) -> Grade:
    """Save Claude Desktop's grade for one answer. The same checks as JobRadar's own grading:
    score kept to 1-5, and a stronger answer that claims facts from neither your resume nor
    your answer is dropped, with a note."""
    m = _mock(s, app_id)
    if m is None or not 0 <= body.index < len(m.questions):
        raise HTTPException(404, "no such question")
    if not body.answer.strip():
        raise HTTPException(422, "the answer is empty")
    if not 1 <= body.score <= 5:
        raise HTTPException(422, "score must be 1-5")
    resume = (DocumentRepo(s).latest("resume") or {}).get("text", "")
    g = make_grade(
        body.answer,
        body.score,
        body.worked,
        body.missing,
        body.stronger,
        resume,
        find_new_claims,
        _skill_vocab(),
        by="claude",
        follow_ups=body.follow_ups,
    )
    m.grades[body.index] = g
    DocumentRepo(s).save(MOCK, m.model_dump(mode="json"), job_fingerprint=app_id, impl=m.impl)
    s.commit()
    return g


# ---- system design round (asked and graded in Claude Desktop) ------------------------------
DESIGN = "design_round"


def _design(s: Session, app_id: str) -> DesignRound | None:
    d = DocumentRepo(s).latest(DESIGN, app_id)
    return DesignRound.model_validate(d) if d else None


class DesignOut(BaseModel):
    round: DesignRound
    summary: DesignSummary
    rubric: dict[str, str]
    tasks: list[str]  # task ids you can ask for instead


def _design_out(d: DesignRound) -> DesignOut:
    return DesignOut(round=d, summary=summarise(d), rubric=design_rubric(), tasks=task_ids())


@router.get("/design/{app_id}", response_model=DesignOut)
def get_design(app_id: str, s: SessionDep) -> DesignOut:
    d = _design(s, app_id)
    if d is None:
        raise HTTPException(404, "no system design round yet")
    return _design_out(d)


@router.post("/design/{app_id}", response_model=DesignOut, status_code=201)
def start_design(app_id: str, s: SessionDep, task: str | None = None) -> DesignOut:
    """A new system design round for this application, set in the job's business (or the
    task you name). Needs no LLM key: Claude Desktop asks and grades it."""
    _, job = _app_job(s, app_id)
    try:
        d = new_round(app_id, job, task)
    except KeyError as e:
        raise HTTPException(422, f"unknown task; pick one of {', '.join(task_ids())}") from e
    DocumentRepo(s).save(DESIGN, d.model_dump(mode="json"), job_fingerprint=app_id, impl=d.impl)
    s.commit()
    return _design_out(d)


class StageIn(BaseModel):
    index: int
    answer: str
    score: int
    worked: list[str] = []
    missing: list[str] = []
    follow_ups: list[FollowUp] = []


@router.post("/design/{app_id}/grade", response_model=DesignOut)
def grade_design_stage(app_id: str, body: StageIn, s: SessionDep) -> DesignOut:
    d = _design(s, app_id)
    if d is None or not 0 <= body.index < len(d.stages):
        raise HTTPException(404, "no such stage")
    if not body.answer.strip():
        raise HTTPException(422, "the answer is empty")
    if not 1 <= body.score <= 5:
        raise HTTPException(422, "score must be 1-5")
    grade_stage(d, body.index, body.answer, body.score, body.worked, body.missing, body.follow_ups)
    DocumentRepo(s).save(DESIGN, d.model_dump(mode="json"), job_fingerprint=app_id, impl=d.impl)
    s.commit()
    return _design_out(d)


# ---- coding round: solved in the web app (tests run in the browser), graded in Claude --------
CODING = "coding_round"


def _coding(s: Session, app_id: str) -> CodingRound | None:
    d = DocumentRepo(s).latest(CODING, app_id)
    return CodingRound.model_validate(d) if d else None


def _save_coding(s: Session, r: CodingRound) -> CodingRound:
    DocumentRepo(s).save(
        CODING, r.model_dump(mode="json"), job_fingerprint=r.application_id, impl=r.impl
    )
    s.commit()
    return r


@router.get("/coding/rubric")
def get_coding_rubric() -> dict[str, Any]:
    return coding_rubric()


@router.get("/coding/{app_id}", response_model=CodingRound)
def get_coding(app_id: str, s: SessionDep) -> CodingRound:
    r = _coding(s, app_id)
    if r is None:
        raise HTTPException(404, "no coding round yet")
    return r


@router.post("/coding/{app_id}", response_model=CodingRound, status_code=201)
def start_coding(app_id: str, s: SessionDep) -> CodingRound:
    """Two problems for this application: one that fits the job, one general; the last
    round's problems are used again only if nothing else is left. No LLM key needed."""
    _, job = _app_job(s, app_id)
    last = _coding(s, app_id)
    return _save_coding(
        s, new_coding_round(app_id, job, {p.id for p in last.problems} if last else None)
    )


class AttemptIn(BaseModel):
    index: int
    code: str
    passed: int
    minutes: float | None = None


@router.post("/coding/{app_id}/attempt", response_model=CodingRound)
def save_attempt(app_id: str, body: AttemptIn, s: SessionDep) -> CodingRound:
    """Your code and how many of the problem's tests it passed in your browser."""
    r = _coding(s, app_id)
    if r is None or not 0 <= body.index < len(r.problems):
        raise HTTPException(404, "no such problem")
    if not body.code.strip():
        raise HTTPException(422, "write some code first")
    record_attempt(r, body.index, body.code, body.passed, body.minutes)
    r.grades.pop(body.index, None)  # a new attempt needs a new grade
    return _save_coding(s, r)


class CodingGradeIn(BaseModel):
    index: int
    score: int
    worked: list[str] = []
    missing: list[str] = []
    follow_ups: list[FollowUp] = []


@router.post("/coding/{app_id}/grade", response_model=CodingRound)
def save_coding_grade(app_id: str, body: CodingGradeIn, s: SessionDep) -> CodingRound:
    """Claude Desktop's grade for an attempt, after its follow-ups."""
    r = _coding(s, app_id)
    if r is None or not 0 <= body.index < len(r.problems):
        raise HTTPException(404, "no such problem")
    if body.index not in r.attempts:
        raise HTTPException(409, "there's no attempt to grade yet: solve it in the web app first")
    if not 1 <= body.score <= 5:
        raise HTTPException(422, "score must be 1-5")
    grade_problem(r, body.index, body.score, body.worked, body.missing, body.follow_ups)
    return _save_coding(s, r)
