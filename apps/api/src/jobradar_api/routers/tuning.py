"""Tuning: how the finder treats specialties and keywords, with a live what-if preview."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter
from jobradar_core.config import TuningPrefs
from jobradar_storage import DocumentRepo, FitScoreRepo
from jobradar_storage.db import FitScoreRow, JobRow
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from ..deps import ConfigDep, SessionDep, fit_impl

router = APIRouter(prefix="/tuning", tags=["tuning"])


class SpecialtyOut(BaseModel):
    key: str
    label: str
    choice: Literal["want", "ok", "hide"]
    default: Literal["want", "ok", "hide"]
    jobs: int  # active jobs with this as their main specialty
    yours: bool  # your resume shows it
    evidence: str | None = None  # the resume line that showed it


class WorkAuthOut(BaseModel):
    flag: str
    label: str
    choice: Literal["ignore", "ok", "hide"]
    jobs: int  # active jobs whose description says so
    example: str | None = None  # one JD sentence that says so


class DealbreakerOut(BaseModel):
    key: str
    label: str
    choice: Literal["ignore", "lower", "hide"]
    jobs: int  # active jobs that have it
    example: str | None = None


class TitleToggle(BaseModel):
    title: str
    skipped: bool


class TuningOut(BaseModel):
    tuning: TuningPrefs
    exclude_keywords: list[str]
    specialties: list[SpecialtyOut]
    unclear_jobs: int  # jobs whose specialty can't be told (treated as neutral)
    expand_titles: bool
    titles: list[TitleToggle]  # what the finder searches for
    hidden: int
    work_auth: list[WorkAuthOut]
    needs_visa_for: list[str]
    work_auth_countries: list[str]  # where the rules can read these limits
    dealbreakers: list[DealbreakerOut] = Field(default_factory=list)


def _resume_text(s: SessionDep) -> str:
    doc = DocumentRepo(s).latest("resume")
    return str((doc or {}).get("text", ""))


@router.get("", response_model=TuningOut)
def get_tuning(s: SessionDep, cfg: ConfigDep) -> TuningOut:
    from jobradar_career_match.specialty import resume_specialties, specialty_labels, yours
    from jobradar_orchestrator import CrawlPipeline
    from jobradar_orchestrator.pipeline import specialty_choices

    specs = resume_specialties(_resume_text(s))
    mine = yours(specs)
    ev = {x.key: x.evidence for x in specs}
    impl = fit_impl(cfg) or ""
    counts = dict(
        s.execute(
            select(FitScoreRow.specialty, func.count())
            .join(JobRow, JobRow.fingerprint == FitScoreRow.job_fingerprint)
            .where(FitScoreRow.impl == impl, JobRow.active)
            .group_by(FitScoreRow.specialty)
        ).all()
    )
    defaults = specialty_choices(cfg.model_copy(update={"tuning": TuningPrefs()}), mine)
    choices = specialty_choices(cfg, mine)
    from jobradar_career_match import load_rules
    from jobradar_career_match.work_auth import work_auth_labels

    wa_rows = s.scalars(
        select(FitScoreRow.work_auth)
        .join(JobRow, JobRow.fingerprint == FitScoreRow.job_fingerprint)
        .where(FitScoreRow.impl == impl, JobRow.active, FitScoreRow.work_auth.is_not(None))
    ).all()
    wa_count: dict[str, int] = {}
    wa_example: dict[str, str] = {}
    for w in wa_rows:
        if w:
            wa_count[w["flag"]] = wa_count.get(w["flag"], 0) + 1
            wa_example.setdefault(w["flag"], w["quote"])
    db_count: dict[str, int] = {}
    db_example: dict[str, str] = {}
    for rows in s.scalars(
        select(FitScoreRow.dealbreakers)
        .join(JobRow, JobRow.fingerprint == FitScoreRow.job_fingerprint)
        .where(FitScoreRow.impl == impl, JobRow.active, FitScoreRow.dealbreakers.is_not(None))
    ).all():
        for d in rows or []:
            db_count[d["key"]] = db_count.get(d["key"], 0) + 1
            db_example.setdefault(d["key"], d["quote"])
    from jobradar_career_match import dealbreaker_labels

    pipe = CrawlPipeline(
        cfg.model_copy(update={"search": cfg.search.model_copy(update={"skip_titles": []})}), s
    )
    skip = {t.lower() for t in cfg.search.skip_titles}
    return TuningOut(
        tuning=cfg.tuning,
        exclude_keywords=cfg.search.exclude_keywords,
        specialties=[
            SpecialtyOut(
                key=k,
                label=label,
                choice=choices[k],
                default=defaults[k],
                jobs=int(counts.get(k, 0)),
                yours=k in mine,
                evidence=ev.get(k) if k in mine else None,
            )
            for k, label in specialty_labels().items()
        ],
        unclear_jobs=int(counts.get(None, 0)),
        expand_titles=cfg.search.expand_titles,
        titles=[TitleToggle(title=t, skipped=t.lower() in skip) for t in pipe.titles()],
        hidden=FitScoreRepo(s).hidden_count(impl) if impl else 0,
        work_auth=[
            WorkAuthOut(
                flag=k,
                label=label,
                choice=cfg.tuning.work_auth.get(k, "ignore"),
                jobs=wa_count.get(k, 0),
                example=wa_example.get(k),
            )
            for k, label in work_auth_labels().items()
        ],
        needs_visa_for=[c.value for c in cfg.tuning.needs_visa_for],
        work_auth_countries=list(load_rules()["work_auth"]["countries"]),
        dealbreakers=[
            DealbreakerOut(
                key=k,
                label=label,
                choice=cfg.tuning.dealbreakers.get(k, "ignore"),
                jobs=db_count.get(k, 0),
                example=db_example.get(k),
            )
            for k, label in dealbreaker_labels().items()
        ],
    )


class PreviewIn(BaseModel):
    tuning: TuningPrefs
    exclude_keywords: list[str] = Field(default_factory=list)


class PreviewRow(BaseModel):
    fingerprint: str
    title: str
    company: str
    specialty: str | None
    before: float | None
    after: float
    before_rank: int | None  # 1-based among shown jobs; None = was hidden or unscored
    rank: int
    why: str | None  # the first tuning reason that changed it


class PreviewOut(BaseModel):
    top: list[PreviewRow]
    hidden: int
    newly_hidden: list[str]  # titles that your draft hides but are shown now (first 8)
    lowered: int
    boosted: int
    total: int


_TUNING_PREFIXES = ("Outside your specialties", "Boosted", "Your specialty")


@router.post("/preview", response_model=PreviewOut)
def preview(body: PreviewIn, s: SessionDep, cfg: ConfigDep) -> PreviewOut:
    """Re-score every job with a draft tuning, in memory. Nothing is saved."""
    from jobradar_orchestrator import CrawlPipeline

    draft = cfg.model_copy(
        update={
            "tuning": body.tuning,
            "search": cfg.search.model_copy(update={"exclude_keywords": body.exclude_keywords}),
        }
    )
    pipe = CrawlPipeline(draft, s)
    jobs = pipe.active_jobs()
    scored = pipe.score_jobs(jobs, with_chance=False)
    impl = fit_impl(cfg) or ""
    fits = FitScoreRepo(s)
    old = {j.fingerprint: fits.get(j.fingerprint, impl) for j in jobs}
    shown_before = sorted(
        (fp for fp, f in old.items() if f and not f.hidden),
        key=lambda fp: -old[fp].score,  # type: ignore[union-attr]
    )
    before_rank = {fp: i + 1 for i, fp in enumerate(shown_before)}
    shown = sorted((p for p in scored if not p[1].hidden), key=lambda p: -p[1].score)
    top = [
        PreviewRow(
            fingerprint=j.fingerprint,
            title=j.title,
            company=j.company,
            specialty=f.specialty,
            before=old[j.fingerprint].score if old[j.fingerprint] else None,  # type: ignore[union-attr]
            after=f.score,
            before_rank=before_rank.get(j.fingerprint),
            rank=i + 1,
            why=next(
                (r for r in f.reasons if r.startswith(_TUNING_PREFIXES[:2]) or _visa(r)), None
            ),
        )
        for i, (j, f) in enumerate(shown[:20])
    ]
    hidden = [(j, f) for j, f in scored if f.hidden]
    return PreviewOut(
        top=top,
        hidden=len(hidden),
        newly_hidden=[j.title for j, _ in hidden if j.fingerprint in before_rank][:8],
        lowered=sum(
            1
            for _, f in scored
            if not f.hidden
            and any(r.startswith(_TUNING_PREFIXES[0]) or _visa(r) for r in f.reasons)
        ),
        boosted=sum(
            1
            for _, f in scored
            if any(r.startswith(_TUNING_PREFIXES[1]) for r in f.reasons) and not f.hidden
        ),
        total=len(scored),
    )


_VISA_REASON = (": Citizens / PR only", ": No visa sponsorship", ": Prefers local candidates")


def _visa(reason: str) -> bool:
    return any(v in reason for v in _VISA_REASON)
