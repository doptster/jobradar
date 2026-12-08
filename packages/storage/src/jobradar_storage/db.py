from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Any, ClassVar

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy import create_engine as _create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker


class Base(DeclarativeBase):
    type_annotation_map: ClassVar[dict[Any, Any]] = {dict[str, Any]: JSON, list[str]: JSON}


class JobRow(Base):
    __tablename__ = "jobs"

    fingerprint: Mapped[str] = mapped_column(String(32), primary_key=True)
    title: Mapped[str] = mapped_column(String(300))
    company: Mapped[str] = mapped_column(String(300), index=True)
    url: Mapped[str] = mapped_column(Text)
    country: Mapped[str] = mapped_column(String(8), index=True)
    city: Mapped[str | None] = mapped_column(String(120))
    work_mode: Mapped[str] = mapped_column(String(16))
    level: Mapped[str] = mapped_column(String(32), index=True)
    track: Mapped[str] = mapped_column(String(16))
    title_family: Mapped[str | None] = mapped_column(String(64))
    # effective monthly salary in the user's currency, denormalised for filtering
    salary_min: Mapped[float | None] = mapped_column(Float)
    salary_max: Mapped[float | None] = mapped_column(Float)
    salary_source: Mapped[str | None] = mapped_column(String(16))  # listed|estimated|derived|None
    active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    first_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reposts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    data: Mapped[dict[str, Any]] = mapped_column(JSON)  # full Job model


class ApplicationRow(Base):
    __tablename__ = "applications"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    job_fingerprint: Mapped[str] = mapped_column(ForeignKey("jobs.fingerprint"), index=True)
    status: Mapped[str] = mapped_column(String(16), index=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    contacts: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)
    log: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)
    follow_up_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    transitions: Mapped[list[TransitionRow]] = relationship(
        back_populates="application", order_by="TransitionRow.at", cascade="all, delete-orphan"
    )


class TransitionRow(Base):
    __tablename__ = "status_transitions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), index=True)
    from_status: Mapped[str | None] = mapped_column(String(16))
    to_status: Mapped[str] = mapped_column(String(16))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    note: Mapped[str | None] = mapped_column(Text)
    application: Mapped[ApplicationRow] = relationship(back_populates="transitions")


class CrawlRunRow(Base):
    __tablename__ = "crawl_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    discovered: Mapped[int] = mapped_column(Integer, default=0)
    updated: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    # while running: {step, source, done, total, found, at}; `at` is a heartbeat
    progress: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)


class FitScoreRow(Base):
    """Output of a FitScorer implementation, keyed by impl@version so versions coexist."""

    __tablename__ = "fit_scores"

    job_fingerprint: Mapped[str] = mapped_column(
        ForeignKey("jobs.fingerprint", ondelete="CASCADE"), primary_key=True
    )
    impl: Mapped[str] = mapped_column(String(64), primary_key=True)
    score: Mapped[float] = mapped_column(Float, index=True)
    components: Mapped[dict[str, Any]] = mapped_column(JSON)
    reasons: Mapped[list[str]] = mapped_column(JSON)
    chance: Mapped[float | None] = mapped_column(Float, nullable=True)
    matched: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    gaps: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    role: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    specialty: Mapped[str | None] = mapped_column(String(32), nullable=True)
    hidden: Mapped[str | None] = mapped_column(Text, nullable=True)
    work_auth: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    dealbreakers: Mapped[list[dict[str, str]] | None] = mapped_column(JSON, nullable=True)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class DocumentRow(Base):
    """User documents: uploaded resume, per-job tailoring results, apply packs.

    `kind` + `job_fingerprint` identify a document; `data` is the producing module's
    JSON (versioned by `impl`). Latest row per (kind, job) wins.
    """

    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(32), index=True)
    job_fingerprint: Mapped[str | None] = mapped_column(String(32), index=True)
    impl: Mapped[str | None] = mapped_column(String(64))
    data: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class EmailEventRow(Base):
    """A classified email and the tracker update it suggests (pending until you decide)."""

    __tablename__ = "email_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    message_id: Mapped[str] = mapped_column(String(300), unique=True)
    uid: Mapped[int] = mapped_column(Integer)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    sender: Mapped[str] = mapped_column(String(300))
    subject: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(32), index=True)
    company: Mapped[str | None] = mapped_column(String(300))
    role: Mapped[str | None] = mapped_column(String(300))
    application_id: Mapped[str | None] = mapped_column(String(36))
    proposed_status: Mapped[str | None] = mapped_column(String(16))
    reason: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[float] = mapped_column(Float, default=0)
    state: Mapped[str] = mapped_column(String(16), index=True)  # pending|accepted|dismissed|info


Index("ix_jobs_filter", JobRow.active, JobRow.country, JobRow.level)


def make_engine(url: str) -> Engine:
    if url.startswith("sqlite:///"):
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    return _create_engine(url, future=True)


def make_session_factory(engine: Engine) -> sessionmaker[Any]:
    return sessionmaker(engine, expire_on_commit=False)
