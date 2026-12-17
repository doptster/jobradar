"""Interview prep tools: the briefing, mock interviews, design rounds and coding rounds."""

from __future__ import annotations

import os
from typing import Any, Literal

from mcp.server.mcpserver.exceptions import ToolError

from .core import (
    CODE_LIMIT,
    PREP_WRITE,
    READ,
    RESUME_LIMIT,
    _call,
    client,
    detail,
    mcp,
)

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
