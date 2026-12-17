"""The MCP server object, the API client, safety annotations and job formatting."""

from __future__ import annotations

from typing import Any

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
Never invent experience the user's resume doesn't show: suggest what to add as [add: ...]
instead.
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
