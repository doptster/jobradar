"""Shared by the prep routes."""

from __future__ import annotations

import os
from typing import Any

from fastapi import HTTPException
from jobradar_prep import (
    FollowUp,
)
from jobradar_storage import ApplicationRepo, JobRepo
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

MOCK = "mock_session"  # document kind of a mock interview session


def app_job(s: Session, app_id: str) -> tuple[Any, Any]:
    app = ApplicationRepo(s).get(app_id)
    job = JobRepo(s).get(app.job_fingerprint) if app else None
    if app is None or job is None:
        raise HTTPException(404, "application not found")
    return app, job


def search_client(cfg: Any) -> Any:
    """An Anthropic client for web-search features, if a Claude key is set; else None."""
    if cfg.llm.provider == "claude" and os.environ.get(cfg.llm.api_key_env):
        import anthropic

        return anthropic.Anthropic()
    return None


class ScoredIn(BaseModel):
    """A grade made outside JobRadar (Claude Desktop through the MCP server)."""

    index: int
    score: int = Field(ge=1, le=5)
    worked: list[str] = []
    missing: list[str] = []
    follow_ups: list[FollowUp] = []
