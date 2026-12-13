"""JobRadar MCP server: lets Claude Desktop / Claude Code use your JobRadar.

Claude calls these tools on your Claude plan; JobRadar itself needs no LLM key for this.
Every tool goes through the JobRadar API (see `client.py`). Ground rules kept here:
- Read tools return compact data: long descriptions are trimmed to keep Claude's context small.
- The only write is saving a job to your tracker. Nothing here applies to a job or sends a
  message for you (assisted apply only).

Run: `uv run jobradar-mcp` (stdio). Register it in Claude Desktop / Claude Code; see
apps/mcp/README.md.
"""

from __future__ import annotations

import logging
import os
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from .client import JobRadarClient, JobRadarError

DESCRIPTION_LIMIT = 6000  # characters of a job description passed to Claude
RESUME_LIMIT = 8000  # characters of resume text passed to Claude
CODE_LIMIT = 8000  # characters of an attempt's code passed to Claude
READ = ToolAnnotations(read_only_hint=True, open_world_hint=False)
# Writes to JobRadar's own data (your prep), never to anyone else.
PREP_WRITE = ToolAnnotations(
    read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False
)

INSTRUCTIONS = """\
JobRadar is the user's self-hosted job-search copilot for Malaysia (MY) and Singapore (SG).
Jobs are identified by `fingerprint`. Fit scores are 0-100 with reasons. Pay is monthly.
Rules: never apply to a job or contact anyone on the user's behalf; drafts are fine, the user
sends them. Quote the job description when you judge fit. Say when pay is an estimate.
Interview prep: `interview_prep` gives everything about one job in one call; mock interviews
run with `start_mock_interview` and `save_mock_grade` (dig in with follow-ups before grading);
system design rounds with `start_design_round` and `save_design_stage`; coding rounds are
solved in the web app, then reviewed with `coding_round_results` and `save_coding_grade`.
Never invent
experience the user's resume doesn't show: suggest what to add as [add: ...] instead.
"""

mcp: MCPServer = MCPServer("JobRadar", instructions=INSTRUCTIONS)
_client: JobRadarClient | None = None


def client() -> JobRadarClient:
    global _client
    if _client is None:
        _client = JobRadarClient()
    return _client


def set_client(c: JobRadarClient | None) -> None:
    """Swap the API client (tests)."""
    global _client
    _client = c


def _call(fn: Any, *args: Any, **kw: Any) -> Any:
    try:
        return fn(*args, **kw)
    except JobRadarError as e:
        raise ToolError(str(e)) from e


# -- formatting --------------------------------------------------------------------------


def pay(job: dict[str, Any]) -> str | None:
    """Monthly pay as the job's country quotes it, e.g. "SGD 12,000-17,000/mo (estimated)"."""
    sal, est = job.get("salary"), False
    if not sal:
        sal, est = job.get("salary_estimate"), True
    if not sal:
        return None
    if sal.get("local_currency") and (sal.get("local_min") or sal.get("local_max")):
        cur, lo, hi = sal["local_currency"], sal.get("local_min"), sal.get("local_max")
    else:
        cur, lo, hi = sal.get("currency"), sal.get("min"), sal.get("max")
    nums = "-".join(f"{v:,.0f}" for v in (lo, hi) if v)
    if not nums:
        return None
    note = ""
    if est:
        src, ratio = sal.get("derived_from"), sal.get("derived_ratio")
        note = (
            f" (rough estimate: {src} pay for a similar role x {ratio}; too little local data)"
            if src and ratio is not None
            else " (estimated)"
        )
    return f"{cur} {nums}/mo{note}"


def summary(job: dict[str, Any]) -> dict[str, Any]:
    """One row of a job list: enough to choose, not the whole ad."""
    fit = job.get("fit") or {}
    return {
        "fingerprint": job["fingerprint"],
        "title": job["title"],
        "company": job["company"],
        "country": job.get("country"),
        "city": job.get("city"),
        "level": job.get("level"),
        "pay": pay(job),
        "fit": fit.get("score"),
        "posted_at": job.get("posted_at"),
        "tracker_status": job.get("application_status"),
        "may_not_be_active": bool(job.get("ghost")),
    }


def detail(job: dict[str, Any]) -> dict[str, Any]:
    """A job with its fit explanation and a trimmed description."""
    fit = job.get("fit") or {}
    desc = job.get("description") or ""
    trimmed = len(desc) > DESCRIPTION_LIMIT
    return {
        **summary(job),
        "url": job.get("url"),
        "work_mode": job.get("work_mode"),
        "employment_type": job.get("employment_type"),
        "skills": job.get("skills") or [],
        "fit_reasons": fit.get("reasons") or [],
        "fit_components": fit.get("components") or {},
        "skills_matched": fit.get("matched") or [],
        "gaps": fit.get("gaps") or [],
        "dealbreakers": fit.get("dealbreakers"),
        "work_auth": fit.get("work_auth"),
        "interview_chance": fit.get("chance"),
        "hidden_by_tuning": fit.get("hidden"),
        "description": desc[:DESCRIPTION_LIMIT] + ("\n[...trimmed]" if trimmed else ""),
    }


# -- read tools --------------------------------------------------------------------------


@mcp.tool(annotations=READ)
def search_jobs(
    query: str | None = None,
    countries: list[Literal["MY", "SG"]] | None = None,
    levels: list[str] | None = None,
    min_fit: float | None = None,
    min_salary: float | None = None,
    salary_currency: Literal["MYR", "SGD", "USD"] | None = None,
    sort: Literal["fit", "chance", "recent", "salary"] = "fit",
    limit: int = 15,
    offset: int = 0,
) -> dict[str, Any]:
    """Search the user's active jobs, best fit first by default.

    query: words in the title or company. levels: e.g. senior, lead, staff, principal,
    manager, head. min_salary is monthly, in salary_currency (default: the user's currency).
    Returns compact rows; call get_job for the full ad and fit explanation.
    """
    page = _call(
        client().get,
        "/jobs",
        q=query,
        country=countries,
        level=levels,
        min_fit=min_fit,
        min_salary=min_salary,
        salary_currency=salary_currency,
        sort=sort,
        limit=max(1, min(limit, 50)),
        offset=max(0, offset),
    )
    return {
        "total": page["total"],
        "hidden_by_tuning": page.get("hidden", 0),
        "jobs": [summary(j) for j in page["items"]],
    }


def _picks(picks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{**summary(p["job"]), "why": p.get("why")} for p in picks]


@mcp.tool(annotations=READ)
def apply_now_picks() -> dict[str, Any]:
    """The user's "Apply now" picks: up to 3 recent jobs above their fit bar whose pay clears
    their minimum, each with the reason it was picked."""
    picks = _picks(_call(client().get, "/jobs/top-picks"))
    return {"count": len(picks), "picks": picks}


@mcp.tool(annotations=READ)
def get_job(fingerprint: str) -> dict[str, Any]:
    """One job in full: description (trimmed), pay, fit score with reasons and components,
    skills matched and missing, dealbreakers and work-visa notes."""
    return detail(_call(client().get, f"/jobs/{fingerprint}"))


@mcp.tool(annotations=READ)
def recruiter_call_prep(fingerprint: str) -> Any:
    """JobRadar's prep for a recruiter call about a job: questions to ask, what to say about
    salary (from the user's minimum and the pay data), and resume points to lead with."""
    return _call(client().get, f"/prep/call/{fingerprint}")


@mcp.tool(annotations=READ)
def whats_new(since: str | None = None) -> Any:
    """What changed since a time (ISO 8601, default: 7 days ago): how many new matches and
    strong ones, new Apply-now picks, tracked jobs whose posting closed, and pay changes."""
    when = since or (datetime.now(UTC) - timedelta(days=7)).isoformat()
    new = _call(client().get, "/jobs/summary", since=when)
    return {**new, "new_picks": _picks(new.get("new_picks") or [])}  # rows, not whole ads


@mcp.tool(annotations=READ)
def tracker() -> dict[str, Any]:
    """The user's application tracker: each tracked job with its status, notes and next
    allowed statuses."""
    apps = _call(client().get, "/applications")
    rows = [
        {
            "application_id": a["id"],
            "status": a.get("status"),
            "job": a.get("job"),
            "notes": a.get("notes"),
            "follow_up_on": a.get("follow_up_on"),
            "allowed_next": a.get("allowed", []),
        }
        for a in apps
    ]
    # An object, not a bare list: an empty list reaches Claude as no content at all.
    return {"count": len(rows), "applications": rows}


@mcp.tool(annotations=READ)
def tracker_reminders() -> dict[str, Any]:
    """Follow-ups due, interviews today or tomorrow, applications with no reply, and likely
    ghosting."""
    items = _call(client().get, "/tracker/reminders")
    return {"count": len(items), "reminders": items}


@mcp.tool(annotations=READ)
def my_resume() -> Any:
    """The user's resume as JobRadar read it: titles, experience, skills and text."""
    return _call(client().get, "/resume")


@mcp.tool(annotations=READ)
def my_search_settings() -> dict[str, Any]:
    """The user's search settings: titles, levels, countries, minimum pay per country,
    must-have and nice-to-have skills, excluded companies and keywords."""
    prefs = _call(client().get, "/preferences")
    search = (prefs.get("preferences") or prefs).get("search", {})
    keep = (
        "titles",
        "levels",
        "regions",
        "salary",
        "posted_within_days",
        "must_have",
        "nice_to_have",
        "exclude_companies",
        "exclude_keywords",
    )
    return {k: search.get(k) for k in keep}


@mcp.tool(annotations=READ)
def crawl_status() -> Any:
    """The latest crawl: when it ran, jobs found and updated, problems per source, and live
    progress if one is running."""
    runs = _call(client().get, "/crawl/runs")
    return runs[0] if runs else {"message": "No crawl has run yet."}


@mcp.tool(annotations=READ)
def salary_data() -> Any:
    """How many listed salaries JobRadar has per country to estimate pay from, and whether
    estimates are on for each (MY needs 20)."""
    return _call(client().get, "/salary/data")


# -- write tools (JobRadar's own data only) ---------------------------------------------


@mcp.tool(
    annotations=ToolAnnotations(
        read_only_hint=False, destructive_hint=False, idempotent_hint=True, open_world_hint=False
    )
)
def save_to_tracker(fingerprint: str) -> dict[str, Any]:
    """Save a job to the user's tracker (status "saved"). This only bookmarks it in JobRadar;
    it does not apply. Ask the user first unless they asked you to save it."""
    try:
        a = client().post("/applications", {"job_fingerprint": fingerprint, "status": "saved"})
    except JobRadarError as e:
        if " 409:" in str(e):
            return {"saved": False, "message": "Already in the tracker."}
        raise ToolError(str(e)) from e
    return {"saved": True, "application_id": a["id"], "job": a.get("job")}


# -- interview prep ------------------------------------------------------------------------
#
# JobRadar's own prep rules (no LLM) give the structure: the interview loop at the job's
# level, what the description stresses, the gaps in the resume, the mock questions and the
# grading rubric. Claude does the thinking on top, on the user's Claude plan.


def _resume() -> dict[str, Any]:
    r = _call(client().get, "/resume") or {}
    text = str(r.get("text") or "")
    return {
        "summary": r.get("summary"),
        "skills": r.get("skills"),
        "text": text[:RESUME_LIMIT] + ("\n[...trimmed]" if len(text) > RESUME_LIMIT else ""),
    }


def _mock_summary(m: dict[str, Any] | None) -> dict[str, Any] | None:
    if not m:
        return None
    grades = m.get("grades") or {}
    qs = m.get("questions") or []
    return {
        "started": m.get("created_at"),
        "graded": len(grades),
        "of": len(qs),
        "scores": [
            {
                "question": qs[int(i)]["question"],
                "category": qs[int(i)]["category"],
                "score": g["score"],
            }
            for i, g in sorted(grades.items(), key=lambda kv: int(kv[0]))
            if int(i) < len(qs)
        ],
    }


@mcp.tool(annotations=READ)
def interview_prep(fingerprint: str) -> dict[str, Any]:
    """Everything to prepare for an interview for one job, in one call: the job (description,
    fit, gaps), what the interview loop usually looks like at its level, what the description
    stresses, resume gaps to have a story for, practice items, what JobRadar knows about the
    company, the user's resume, and, if the job is in the tracker, its status, prep plan and
    past mock-interview scores. Use it to brief the user; add company research from web search
    if you have it, citing links."""
    job = _call(client().get, f"/jobs/{fingerprint}")
    fit = job.get("fit") or {}
    company = _call(client().get, "/prep/about", company=job["company"], fp=fingerprint)
    out: dict[str, Any] = {
        "job": detail(job),
        "role_match": fit.get("role"),  # what the job demands vs. where the resume shows it
        "prep_brief": _call(client().get, f"/prep/brief/{fingerprint}"),
        "company": {
            "name": job["company"],
            "posted_by_recruiter": company.get("recruiter"),  # the client isn't named
            "jobradar_knows": company.get("known"),
            "saved_research": company.get("about"),
        },
        "resume": _resume(),
        "tracker": None,
    }
    if not (job.get("description") or "").strip():
        # alert-email jobs carry no description: the brief and mock questions are then generic
        out["description_missing"] = (
            "JobRadar has no description for this job (it came from an alert email), so the "
            "brief and mock questions are generic. Ask the user to paste the job description "
            "and base the prep on it."
        )
    app_id = job.get("application_id")
    if app_id:
        plan = client().get_or_none(f"/prep/plan/{app_id}")
        out["tracker"] = {
            "application_id": app_id,
            "status": job.get("application_status"),
            "interview_date": plan.get("interview_date") if plan else None,
            "prep_sessions_done": f"{sum(x['done'] for x in plan['sessions'])} of "
            f"{len(plan['sessions'])}"
            if plan
            else None,
            "last_mock_interview": _mock_summary(client().get_or_none(f"/prep/mock/{app_id}")),
            "last_design_round": (client().get_or_none(f"/prep/design/{app_id}") or {}).get(
                "summary"
            ),
        }
    return out


def _application_id(fingerprint: str) -> tuple[str, dict[str, Any]]:
    job = _call(client().get, f"/jobs/{fingerprint}")
    app_id = job.get("application_id")
    if not app_id:
        raise ToolError(
            "This job isn't in the user's tracker yet, and mock interviews are kept per tracked "
            "job. Ask the user, then call save_to_tracker and try again."
        )
    return str(app_id), job


def _mock_view(m: dict[str, Any]) -> list[dict[str, Any]]:
    grades = m.get("grades") or {}
    return [
        {
            "index": i,
            "question": q["question"],
            "category": q["category"],
            "proves": q["proves"],
            "about_a_gap": q.get("gap", False),  # the job asks for it; the resume doesn't show it
            "jd_line": q.get("jd_line"),
            "resume_line": q.get("resume_line"),  # a deep dive into this line of the resume
            "graded": str(i) in grades,
        }
        for i, q in enumerate(m.get("questions") or [])
    ]


@mcp.tool(annotations=PREP_WRITE)
def start_mock_interview(
    fingerprint: str, fresh: bool = False, focus: Literal["mixed", "resume"] = "mixed"
) -> dict[str, Any]:
    """Start (or continue) a 5-question mock interview for a tracked job. JobRadar picks the
    questions: gaps the job asks about first, then a deep dive into a line of the user's
    resume, then strengths. focus="resume": every question digs into a resume line. Returns
    the questions, the grading rubric (with follow-up guidance) and the user's resume. Ask ONE
    question at a time, dig in with follow-ups, then grade the whole exchange and save it with
    save_mock_grade before asking the next. fresh=True starts a new set even if one is
    unfinished."""
    app_id, job = _application_id(fingerprint)
    m = None if fresh else client().get_or_none(f"/prep/mock/{app_id}")
    if (
        m is None
        or len(m.get("grades") or {}) == len(m.get("questions") or [])
        or m.get("focus", "mixed") != focus
    ):
        m = _call(client().post, f"/prep/mock/{app_id}", grader="claude", focus=focus)
    return {
        "job": {k: job.get(k) for k in ("title", "company", "level", "country")},
        "questions": _mock_view(m),
        "rubric": _call(client().get, "/prep/rubric"),
        "resume": _resume(),
        "how_to_run": (
            "Ask the ungraded questions in order, one per message, like an interviewer. "
            "After each answer, ask up to the rubric's follow_ups count of follow-up questions, "
            "one at a time, each aimed at the vaguest or weakest part of what they said (the "
            "rubric's probes are examples by category); skip them if the answer already covers "
            "it. Then score the whole exchange 1-5 against the rubric (be honest: 3 = "
            "acceptable for this level; 'depth' is how it held up under the follow-ups), list "
            "up to 3 things that worked and up to 3 missing, write a stronger answer using only "
            "the user's resume and their answers ([add: ...] for missing details), call "
            "save_mock_grade with the follow-ups and answers, then show the feedback and ask "
            "the next question. A question with a resume_line digs into that line: ask how it "
            "was measured and what was the user's own part."
        ),
    }


@mcp.tool(annotations=PREP_WRITE)
def save_mock_grade(
    fingerprint: str,
    question_index: int,
    answer: str,
    score: int,
    worked: list[str],
    missing: list[str],
    stronger_answer: str | None = None,
    follow_ups: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Save your grade for one mock-interview answer in JobRadar (score 1-5, up to 3 points
    that worked and up to 3 missing, and a stronger answer built only from the user's resume
    and answers). follow_ups: the follow-ups you asked, as [{"question", "answer"}]. JobRadar
    drops a stronger answer that adds facts from none of these and says why: show the user
    that note instead. Weak answers feed the user's weekly practice."""
    app_id, _ = _application_id(fingerprint)
    g = _call(
        client().post,
        f"/prep/mock/{app_id}/grade",
        {
            "index": question_index,
            "answer": answer,
            "score": score,
            "worked": worked,
            "missing": missing,
            "stronger": stronger_answer,
            "follow_ups": follow_ups or [],
        },
    )
    m = _call(client().get, f"/prep/mock/{app_id}")
    left = [q for q in _mock_view(m) if not q["graded"]]
    return {
        "saved": {k: g.get(k) for k in ("score", "worked", "missing", "stronger", "note")},
        "next_question": left[0] if left else None,
        "finished": not left,
        "results": _mock_summary(m) if not left else None,
    }


@mcp.tool(annotations=READ)
def mock_interview_results(fingerprint: str) -> Any:
    """The latest mock interview for a tracked job: each question with the user's answer, the
    score, what worked, what was missing and the stronger answer."""
    app_id, _ = _application_id(fingerprint)
    m = client().get_or_none(f"/prep/mock/{app_id}")
    if m is None:
        return {"message": "No mock interview for this job yet."}
    grades = m.get("grades") or {}
    return {
        "started": m.get("created_at"),
        "questions": [{**q, "grade": grades.get(str(q["index"]))} for q in _mock_view(m)],
    }


def _design_view(out: dict[str, Any]) -> dict[str, Any]:
    d = out["round"]
    grades = d.get("grades") or {}
    return {
        "task": {"title": d["title"], "prompt": d["prompt"], "other_tasks": out.get("tasks")},
        "stages": [
            {
                "index": i,
                "name": st["name"],
                "minutes": st["minutes"],
                "ask": st["ask"],
                "strong_answer_covers": st["covers"],  # show only after grading the stage
                "graded": str(i) in grades,
            }
            for i, st in enumerate(d["stages"])
        ],
        "strong_design_outline": d["outline"],
        "rubric": out.get("rubric"),
        "summary": out.get("summary"),
    }


@mcp.tool(annotations=PREP_WRITE)
def start_design_round(
    fingerprint: str, fresh: bool = False, task: str | None = None
) -> dict[str, Any]:
    """Start (or continue) a ~45-minute system design round for a tracked job, set in the
    job's own business (a payments job designs a wallet, a growth job an experimentation
    platform). Returns the task, the stages (each with minutes and what a strong answer
    covers), the components of a strong design and the rubric. Run it stage by stage: ask,
    dig in with up to 2 follow-ups, grade, save with save_design_stage. Don't show
    strong_answer_covers or the outline before the user has answered. task: one of
    other_tasks to practise a different problem (starts a new round)."""
    app_id, _ = _application_id(fingerprint)
    out = None if fresh or task else client().get_or_none(f"/prep/design/{app_id}")
    if out is None or out["summary"]["graded"] == out["summary"]["of"]:
        params = {"task": task} if task else {}
        out = _call(client().post, f"/prep/design/{app_id}", None, **params)
    return {
        **_design_view(out),
        "how_to_run": (
            "Give the task and say the user can ask clarifying questions as in a real round. "
            "Then take the ungraded stages in order, one per message, with its target minutes. "
            "After each answer ask up to 2 follow-ups aimed at the weakest part (scale, "
            "failure, trade-off), then score the stage 1-5 against the rubric (3 = acceptable "
            "for this level), list up to 3 things that worked and up to 3 missing, call "
            "save_design_stage, then show the score, the feedback, what a strong answer "
            "covers, and the time taken vs the target. At the end, give the scorecard."
        ),
    }


@mcp.tool(annotations=PREP_WRITE)
def save_design_stage(
    fingerprint: str,
    stage_index: int,
    answer: str,
    score: int,
    worked: list[str],
    missing: list[str],
    follow_ups: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Save your grade for one stage of the system design round (score 1-5, up to 3 points
    that worked and up to 3 missing, the follow-ups as [{"question", "answer"}]). JobRadar
    records how many minutes the stage took. Returns the next stage, or the scorecard at the
    end."""
    app_id, _ = _application_id(fingerprint)
    out = _call(
        client().post,
        f"/prep/design/{app_id}/grade",
        {
            "index": stage_index,
            "answer": answer,
            "score": score,
            "worked": worked,
            "missing": missing,
            "follow_ups": follow_ups or [],
        },
    )
    view = _design_view(out)
    saved = out["round"]["grades"][str(stage_index)]
    left = [st for st in view["stages"] if not st["graded"]]
    return {
        "saved": {k: saved.get(k) for k in ("score", "worked", "missing", "minutes")},
        "strong_answer_covers": view["stages"][stage_index]["strong_answer_covers"],
        "next_stage": left[0] if left else None,
        "finished": not left,
        "scorecard": out["summary"] if not left else None,
        "strong_design_outline": view["strong_design_outline"] if not left else None,
    }


@mcp.tool(annotations=READ)
def design_round_results(fingerprint: str) -> Any:
    """The latest system design round for a tracked job: the task, each stage with the user's
    answer, follow-ups, score, feedback and time taken, and the scorecard."""
    app_id, _ = _application_id(fingerprint)
    out = client().get_or_none(f"/prep/design/{app_id}")
    if out is None:
        return {"message": "No system design round for this job yet."}
    grades = out["round"].get("grades") or {}
    view = _design_view(out)
    return {
        **view,
        "stages": [{**st, "grade": grades.get(str(st["index"]))} for st in view["stages"]],
    }


def _web(path: str) -> str:
    return os.environ.get("JOBRADAR_WEB_URL", "http://127.0.0.1:3000").rstrip("/") + path


def _coding_view(r: dict[str, Any], with_code: bool) -> list[dict[str, Any]]:
    out = []
    for i, p in enumerate(r.get("problems") or []):
        a = (r.get("attempts") or {}).get(str(i))
        row: dict[str, Any] = {
            "index": i,
            "title": p["title"],
            "statement": p["statement"],
            "tests": len(p["tests"]),
            "hints": p.get("hints"),  # only if the user asks for one
            "attempt": None,
            "grade": (r.get("grades") or {}).get(str(i)),
        }
        if a:
            code = a["code"]
            row["attempt"] = {
                "passed": f"{a['passed']} of {a['total']} tests",
                "minutes": a.get("minutes"),
                "target_minutes": r.get("minutes"),
                **(
                    {
                        "code": code[:CODE_LIMIT]
                        + ("\n// [...trimmed]" if len(code) > CODE_LIMIT else "")
                    }
                    if with_code
                    else {}
                ),
            }
        out.append(row)
    return out


@mcp.tool(annotations=PREP_WRITE)
def start_coding_round(fingerprint: str, fresh: bool = False) -> dict[str, Any]:
    """Start (or continue) a coding round for a tracked job: two problems (one that fits the
    job, one general) that the user solves in JavaScript on JobRadar's web page, where the
    tests run in their browser and a timer runs. Give the user the link; when they've
    submitted, call coding_round_results to review. fresh=True picks new problems."""
    app_id, _ = _application_id(fingerprint)
    r = None if fresh else client().get_or_none(f"/prep/coding/{app_id}")
    if r is None or len(r.get("grades") or {}) == len(r.get("problems") or []):
        r = _call(client().post, f"/prep/coding/{app_id}")
    return {
        "solve_at": _web(f"/prep/coding/{app_id}"),
        "problems": _coding_view(r, with_code=False),
        "how_to_run": (
            "Give the user the solve_at link and the problem titles (not the hints). Tell them "
            "to talk through their approach in chat first if they want, like a real round, "
            "then solve each problem there, run the tests and press Submit, and come back."
        ),
    }


@mcp.tool(annotations=READ)
def coding_round_results(fingerprint: str) -> Any:
    """The latest coding round for a tracked job: each problem with the user's submitted code,
    tests passed, minutes taken, and any grade, plus the rubric and follow-up questions to
    ask. Review an attempt like an interviewer: ask follow-ups one at a time, then grade it
    with save_coding_grade."""
    app_id, _ = _application_id(fingerprint)
    r = client().get_or_none(f"/prep/coding/{app_id}")
    if r is None:
        return {"message": "No coding round for this job yet: start one with start_coding_round."}
    return {
        "solve_at": _web(f"/prep/coding/{app_id}"),
        "problems": _coding_view(r, with_code=True),
        "rubric": _call(client().get, "/prep/coding/rubric"),
    }


@mcp.tool(annotations=PREP_WRITE)
def save_coding_grade(
    fingerprint: str,
    problem_index: int,
    score: int,
    worked: list[str],
    missing: list[str],
    follow_ups: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Save your grade for the user's latest attempt at a coding problem (score 1-5, up to 3
    points that worked and up to 3 missing, the follow-ups as [{"question", "answer"}])."""
    app_id, _ = _application_id(fingerprint)
    r = _call(
        client().post,
        f"/prep/coding/{app_id}/grade",
        {
            "index": problem_index,
            "score": score,
            "worked": worked,
            "missing": missing,
            "follow_ups": follow_ups or [],
        },
    )
    view = _coding_view(r, with_code=False)
    left = [p for p in view if not p["grade"]]
    return {
        "saved": view[problem_index]["grade"],
        "next_problem": left[0] if left else None,
        "finished": not left,
    }


# -- shortcuts (MCP prompts: they show in Claude's prompt menu) ------------------------------

_FIND = (
    "First find the job: if '{job}' is a JobRadar fingerprint use it; otherwise look it up with "
    "search_jobs and tracker, and if more than one job matches, ask me which."
)


@mcp.prompt(title="Prep me for an interview")
def prep_for_interview(job: str) -> str:
    """A tailored interview briefing for one job: what they want, likely questions, your
    stories and gaps, questions to ask."""
    return f"""Help me prepare for my interview for: {job}

{_FIND.format(job=job)}
Then call interview_prep. If it says the description is missing, ask me to paste the job
description before going on. If you can search the web and the job isn't posted by a recruiter
for an unnamed client, look up the company: what it does, recent news (last 12 months), and
its tech stack or engineering blog. Cite links, and say so if you find nothing reliable.

Then give me the briefing as ONE artifact: a single self-contained HTML page (no external
data, no forms) with a header (job title, company, location and work mode, fit score, years
asked vs mine, skills covered, pay with "estimated" when it is) and one tab per prep area.
Tabs switch with clicks and arrow keys; the open tab is in the URL hash. The tabs:
1. Overview: the finding in one sentence, then a match board: each thing the role wants, a
   short quote from the job description, and a bar for how clearly my resume proves it
   (strong / partly shown / needs a number). Say the bars are your judgment.
2. What they want: the 3-6 things that matter most, each with the quote and my evidence.
3. Interview rounds: the loop at this level, the round mix from prep_brief, and what to
   prepare for each focus area.
4. Likely questions: 6-8, each with which of my experiences to use and what to cover.
5. Your gaps: each gap, why it matters here, and an honest way to handle it.
6. Company: news with links (or "nothing reliable found"), and what JobRadar knows.
7. Questions to ask: 3-5 sharp ones.
8. Practice: a checklist (ticks kept in the browser) from prep_brief's practice and focus
   items, the mock-interview questions if there are any, a day-by-day plan if there's an
   interview date, and how to start the "Mock interview" shortcut.
Keep it calm and readable in light and dark mode and on a phone. After the artifact, give me
a 3-line summary in chat.

Use only facts from my resume; never invent experience. Where a strong answer needs a detail
my resume doesn't show, write [add: what kind of detail]. End by offering a mock interview."""


@mcp.prompt(title="Mock interview")
def mock_interview(job: str) -> str:
    """A 5-question mock interview for one job, graded answer by answer and saved in
    JobRadar."""
    return f"""Run a mock interview with me for: {job}

{_FIND.format(job=job)}
Then call start_mock_interview (if the job isn't in my tracker, ask me before saving it).
If the job has no description in JobRadar (get_job), its questions are generic: ask me to
paste the description, and swap in sharper questions about what it stresses if that helps.

Act as the interviewer. Ask one question at a time and wait for my answer; don't show the
other questions. After each answer, dig in like a real interviewer: ask up to 2 follow-ups,
one at a time, at the vaguest or weakest part of what I said (how I measured it, what I did
myself, what breaks at 10x, what I'd do differently). Don't give feedback until the
follow-ups are done. Then grade the whole exchange against the rubric, call save_mock_grade
with the follow-ups, and show me: the score out of 5, what worked, what was missing, and the
stronger answer (or JobRadar's note if it dropped it). Be honest: 3 means acceptable for this
level. Then ask the next question. At the end, summarise my scores and the 2-3 things to
practise first."""


@mcp.prompt(title="Resume deep dive")
def resume_deep_dive(job: str) -> str:
    """Interviewers pick lines from your resume and dig in: practise defending yours."""
    return f"""Grill me on my own resume, for: {job}

{_FIND.format(job=job)}
Then call start_mock_interview with focus="resume" (if the job isn't in my tracker, ask me
before saving it). Each question is about a line of my resume. Act as a sceptical but fair
interviewer: one question at a time, then up to 2 follow-ups on whatever I left vague (how it
was measured, the starting point, what I did versus the team, what went wrong). Then grade
the exchange, call save_mock_grade with the follow-ups, and show me the score, what worked,
what was missing, and a stronger answer from my resume and my answers only. Point out any
line where my story didn't match what the resume claims, and suggest how to reword the line.
At the end, list the resume lines I should rehearse or reword."""


@mcp.prompt(title="System design round")
def system_design_round(job: str) -> str:
    """A ~45-minute system design interview set in the job's own business, graded stage by
    stage and timed."""
    return f"""Run a system design interview with me for: {job}

{_FIND.format(job=job)}
Then call start_design_round (if the job isn't in my tracker, ask me before saving it).
Give me the task and the time budget, then act as the interviewer: take one stage at a time,
let me ask clarifying questions and answer them like an interviewer would (make up sensible
numbers if I ask), and don't hint at what a strong answer covers. After each stage, ask up to
2 follow-ups at the weakest part (scale, failures, trade-offs), then grade it, call
save_design_stage, and show me the score, what worked, what was missing, what a strong answer
covers, and my time against the target. Be honest: 3 means acceptable for this level.

At the end, give me the scorecard as ONE artifact: a self-contained HTML page (no external
data) with the task, a row per stage (score, time vs target, the one thing to fix), a simple
diagram of a strong design drawn in inline SVG from strong_design_outline, and the 3 things to
practise first. Keep it readable in light and dark mode and on a phone."""


@mcp.prompt(title="Recruiter call prep")
def recruiter_call(job: str) -> str:
    """Get ready for a recruiter call: what to ask, what to say about pay, what to lead
    with."""
    return f"""Prepare me for a recruiter call about: {job}

{_FIND.format(job=job)}
Then call recruiter_call_prep and get_job. Give me: a 30-second pitch for this role from my
resume, the questions to ask (most important first), what to say about salary (my range and
how to anchor it; say when pay is an estimate), and anything in the post to clarify."""


@mcp.prompt(title="Coding round")
def coding_round(job: str) -> str:
    """Two timed coding problems that fit the job, solved in JobRadar with tests in your
    browser, then reviewed and graded here with follow-ups."""
    return f"""Run a coding round with me for: {job}

{_FIND.format(job=job)}
Then call start_coding_round (if the job isn't in my tracker, ask me before saving it) and
give me the link and the problem titles. Offer to hear my approach first, as in a real round:
if I explain it, ask one clarifying question as an interviewer would, but don't solve it for
me. Give a hint only if I ask.

When I say I've submitted, call coding_round_results. For each attempted problem, review my
code like an interviewer: ask up to 3 follow-ups one at a time (complexity and whether I can
do better, edge cases the tests missed, what changes at scale), then grade it against the
rubric, call save_coding_grade with the follow-ups, and show me the score, what worked, what
was missing, a cleaner version of my solution if it helps (same approach unless mine was
wrong), and my time against the target. Be honest: 3 means acceptable for this level."""


def main() -> None:
    logging.getLogger("httpx").setLevel(logging.WARNING)  # no line per API request
    mcp.run("stdio")


if __name__ == "__main__":
    main()
