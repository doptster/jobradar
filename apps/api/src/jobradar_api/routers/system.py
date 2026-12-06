from __future__ import annotations

import logging
from collections import Counter
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, BackgroundTasks
from jobradar_core import __version__, registry
from jobradar_core.models import utcnow
from jobradar_orchestrator import CrawlPipeline
from jobradar_storage import ApplicationRepo, CrawlRunRepo
from jobradar_storage.db import CrawlRunRow, JobRow
from sqlalchemy import func, select

from ..deps import ConfigDep, SessionDep, get_config, session_factory
from ..schemas import CrawlRunOut, Stats

router = APIRouter(tags=["system"])
log = logging.getLogger(__name__)


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


@router.get("/config")
def config(cfg: ConfigDep) -> dict[str, Any]:
    """User preferences (secrets never live in config; keys come from env)."""
    return cfg.model_dump(mode="json", exclude={"storage"})


@router.get("/modules")
def modules(cfg: ConfigDep) -> dict[str, Any]:
    """Which implementation is active per module, and which are installed."""
    active = cfg.modules.model_dump()
    sources = sorted(cfg.enabled_sources())
    out: dict[str, Any] = {
        kind: {"active": active.get(kind, {}).get("impl"), "available": registry.available(kind)}
        for kind in registry.GROUPS
    }
    out["sources"]["active"] = ", ".join(sources)
    return out


def _run_crawl() -> None:
    from jobradar_storage import load_effective_config

    with session_factory()() as s:
        res = CrawlPipeline(load_effective_config(s, get_config()), s).run()
    log.info("crawl finished: %s", res)
    from .boards import refresh_boards

    refresh_boards()


@router.post("/crawl", status_code=202)
def trigger_crawl(bg: BackgroundTasks, s: SessionDep) -> dict[str, str]:
    CrawlRunRepo(s).close_dead()  # a crawl cut off by a restart must not block a new one
    running = s.scalar(select(CrawlRunRow).where(CrawlRunRow.finished_at.is_(None)))
    if running:
        return {"status": "already running", "run_id": running.id}
    bg.add_task(_run_crawl)
    return {"status": "started"}


def _run_out(r: CrawlRunRow) -> CrawlRunOut:
    return CrawlRunOut(
        id=r.id,
        started_at=r.started_at,
        finished_at=r.finished_at,
        discovered=r.discovered,
        updated=r.updated,
        errors=r.errors or {},
        progress=r.progress,
    )


@router.get("/crawl/runs", response_model=list[CrawlRunOut])
def crawl_runs(s: SessionDep) -> list[CrawlRunOut]:
    CrawlRunRepo(s).close_dead()
    return [_run_out(r) for r in CrawlRunRepo(s).latest()]


@router.get("/stats", response_model=Stats)
def stats(s: SessionDep) -> Stats:
    active = JobRow.active.is_(True)
    week = utcnow() - timedelta(days=7)
    CrawlRunRepo(s).close_dead()
    runs = CrawlRunRepo(s).latest(1)
    return Stats(
        active_jobs=s.scalar(select(func.count()).where(active)) or 0,
        new_this_week=s.scalar(select(func.count()).where(active, JobRow.first_seen >= week)) or 0,
        by_country={
            c: n
            for c, n in s.execute(
                select(JobRow.country, func.count()).where(active).group_by(JobRow.country)
            )
        },
        applications=dict(Counter(a.status.value for a in ApplicationRepo(s).list())),
        last_crawl=_run_out(runs[0]) if runs else None,
    )
