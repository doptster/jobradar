"""Persistence layer. Core tables only; feature modules add their own prefixed tables
and migration branches (see docs/adr/0003-module-owned-tables.md)."""

from .db import Base, make_engine, make_session_factory
from .repositories import ApplicationRepo, JobRepo

__all__ = ["ApplicationRepo", "Base", "JobRepo", "make_engine", "make_session_factory"]
