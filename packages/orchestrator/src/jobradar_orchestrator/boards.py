"""Boards found for companies you've seen.

Jobs reach you through alert emails and jobs you add, often from companies JobRadar doesn't
watch. After each crawl, email sync or added job, each such company (not a recruiter) is
checked once for its own job board on Greenhouse, Lever, Ashby or SmartRecruiters (at most 4
requests per company, at most 10 companies per run). A company without a board is checked
again after 30 days. Boards found are offered for your watchlist; nothing is added for you.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from jobradar_core.config import AppConfig
from jobradar_core.models import Job, company_key
from jobradar_storage import DocumentRepo, JobRepo
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .manual import BoardHit, find_board, is_recruiter, watched_companies

KIND = "board_probe"
PER_RUN = 10
RECHECK = timedelta(days=30)
FROM_SOURCES = ("email_alerts:", "manual:")


class Probe(BaseModel):
    company: str
    status: Literal["found", "none", "dismissed"]
    checked_at: datetime
    ats: str | None = None
    board: str | None = None
    jobs: int = 0


class BoardSuggestion(BaseModel):
    key: str
    company: str
    ats: str
    board: str
    jobs: int  # open jobs on that board when checked
    seen: int  # jobs from this company that reached you by email or that you added


def _aware(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def _probes(s: Session) -> dict[str, Probe]:
    doc = DocumentRepo(s).latest(KIND) or {}
    return {k: Probe.model_validate(v) for k, v in doc.get("companies", {}).items()}


def _save(s: Session, probes: dict[str, Probe]) -> None:
    DocumentRepo(s).save(
        KIND, {"companies": {k: p.model_dump(mode="json") for k, p in probes.items()}}
    )


def _watched_boards(cfg: AppConfig) -> set[tuple[str, str]]:
    out = set()
    for ats, sc in cfg.sources.items():
        opts: dict[str, Any] = sc.model_dump()
        out |= {(ats, b) for b in opts.get("boards") or []}
    return out


def seen_companies(jobs: list[Job], watched: set[str]) -> dict[str, tuple[str, int]]:
    """company key -> (display name, jobs seen) for unwatched, named, non-recruiter companies
    whose jobs came from alert emails or were added by you."""
    names: dict[str, Counter[str]] = {}
    for j in jobs:
        if not any(src.startswith(FROM_SOURCES) for src in j.sources):
            continue
        key = company_key(j.company)
        if not key or key in watched or is_recruiter(j):
            continue
        names.setdefault(key, Counter())[j.company] += 1
    return {k: (c.most_common(1)[0][0], sum(c.values())) for k, c in names.items()}


def suggestions(cfg: AppConfig, s: Session, jobs: list[Job] | None = None) -> list[BoardSuggestion]:
    jobs = jobs if jobs is not None else JobRepo(s).all()
    seen = seen_companies(jobs, watched_companies(cfg))
    boards = _watched_boards(cfg)
    out = [
        BoardSuggestion(
            key=k,
            company=p.company,
            ats=p.ats or "",
            board=p.board or "",
            jobs=p.jobs,
            seen=seen[k][1] if k in seen else 0,
        )
        for k, p in _probes(s).items()
        if p.status == "found" and k in seen and (p.ats, p.board) not in boards
    ]
    return sorted(out, key=lambda b: (-b.seen, b.company))


def suggest_boards(
    cfg: AppConfig,
    s: Session,
    now: datetime | None = None,
    probe: Callable[[str], BoardHit | None] | None = None,
    limit: int = PER_RUN,
) -> list[BoardSuggestion]:
    """Check up to `limit` not-yet-checked companies, save what was found, and return the
    current suggestions. Never raises on a network error (that company is tried next time)."""
    now = now or datetime.now(UTC)
    probe = probe or find_board
    jobs = JobRepo(s).all()
    seen = seen_companies(jobs, watched_companies(cfg))
    probes = _probes(s)
    due = [
        k
        for k in sorted(seen, key=lambda k: -seen[k][1])
        if k not in probes
        or (probes[k].status == "none" and now - _aware(probes[k].checked_at) > RECHECK)
    ]
    changed = False
    for key in due[:limit]:
        name = seen[key][0]
        try:
            hit = probe(name)
        except Exception:
            continue
        probes[key] = (
            Probe(
                company=name,
                status="found",
                checked_at=now,
                ats=hit.ats,
                board=hit.board,
                jobs=hit.jobs,
            )
            if hit
            else Probe(company=name, status="none", checked_at=now)
        )
        changed = True
    if changed:
        _save(s, probes)
        s.commit()
    return suggestions(cfg, s, jobs)


def dismiss_board(s: Session, key: str) -> bool:
    probes = _probes(s)
    if key not in probes:
        return False
    probes[key].status = "dismissed"
    _save(s, probes)
    s.commit()
    return True
