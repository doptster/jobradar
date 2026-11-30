"""Persistence layer. Core tables only; feature modules add their own prefixed tables
and migration branches (see docs/adr/0003-module-owned-tables.md)."""

from .db import Base, make_engine, make_session_factory
from .repositories import (
    ApplicationRepo,
    CrawlRunRepo,
    DocumentRepo,
    FitScoreRepo,
    JobFilter,
    JobRepo,
    ScoredJob,
    load_effective_config,
)

__all__ = [
    "ApplicationRepo",
    "Base",
    "CrawlRunRepo",
    "DocumentRepo",
    "FitScoreRepo",
    "JobFilter",
    "JobRepo",
    "ScoredJob",
    "load_effective_config",
    "make_engine",
    "make_session_factory",
]
