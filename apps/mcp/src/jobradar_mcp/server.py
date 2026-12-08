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
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from .client import JobRadarClient, JobRadarError

DESCRIPTION_LIMIT = 6000  # characters of a job description passed to Claude
READ = ToolAnnotations(read_only_hint=True, open_world_hint=False)

INSTRUCTIONS = """\
JobRadar is the user's self-hosted job-search copilot for Malaysia (MY) and Singapore (SG).
Jobs are identified by `fingerprint`. Fit scores are 0-100 with reasons. Pay is monthly.
Rules: never apply to a job or contact anyone on the user's behalf; drafts are fine, the user
sends them. Quote the job description when you judge fit. Say when pay is an estimate.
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


def main() -> None:
    logging.getLogger("httpx").setLevel(logging.WARNING)  # no line per API request
    mcp.run("stdio")


if __name__ == "__main__":
    main()
