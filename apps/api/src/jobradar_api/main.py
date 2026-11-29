from __future__ import annotations

from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from jobradar_core import __version__, registry
from jobradar_core.config import AppConfig
from jobradar_core.models import Country, Job, Level
from jobradar_storage import JobRepo
from jobradar_storage.repositories import JobFilter
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .deps import get_config, get_session

app = FastAPI(title="JobRadar API", version=__version__)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

SessionDep = Annotated[Session, Depends(get_session)]
ConfigDep = Annotated[AppConfig, Depends(get_config)]


class JobOut(Job):
    pass


class JobPage(BaseModel):
    items: list[JobOut]
    total: int


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


@app.get("/config")
def config(cfg: ConfigDep) -> dict[str, Any]:
    """User preferences (secrets are never stored in config; keys come from env)."""
    return cfg.model_dump(mode="json", exclude={"storage"})


@app.get("/modules")
def modules(cfg: ConfigDep) -> dict[str, Any]:
    """Which implementation is active per module, and which are installed."""
    active = cfg.modules.model_dump()
    return {
        kind: {"active": active.get(kind, {}).get("impl"), "available": registry.available(kind)}
        for kind in registry.GROUPS
    }


@app.get("/jobs", response_model=JobPage)
def list_jobs(
    s: SessionDep,
    cfg: ConfigDep,
    q: str | None = None,
    country: Annotated[list[Country] | None, Query()] = None,
    level: Annotated[list[Level] | None, Query()] = None,
    min_salary: float | None = None,
    max_salary: float | None = None,
    include_estimated: bool | None = None,
    include_unknown: bool | None = None,
    limit: int = Query(50, le=200),
    offset: int = 0,
) -> JobPage:
    sp = cfg.search.salary
    jobs, total = JobRepo(s).search(
        JobFilter(
            q=q,
            countries=country,
            levels=level,
            min_salary=min_salary,
            max_salary=max_salary,
            include_estimated=sp.include_estimated
            if include_estimated is None
            else include_estimated,
            include_unknown=sp.include_unknown if include_unknown is None else include_unknown,
            limit=limit,
            offset=offset,
        )
    )
    return JobPage(items=[JobOut.model_validate(j.model_dump()) for j in jobs], total=total)


@app.get("/jobs/{fingerprint}", response_model=JobOut)
def get_job(fingerprint: str, s: SessionDep) -> JobOut:
    job = JobRepo(s).get(fingerprint)
    if job is None:
        raise HTTPException(404, "job not found")
    return JobOut.model_validate(job.model_dump())
