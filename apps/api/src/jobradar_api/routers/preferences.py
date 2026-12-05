"""Portal-editable preferences, onboarding suggestions from the resume, watchlist checks."""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, BackgroundTasks, HTTPException
from jobradar_core import registry
from jobradar_core.config import UserPreferences, editable_view, effective_config
from jobradar_core.models import Level
from jobradar_storage import DocumentRepo
from pydantic import BaseModel, ValidationError

from ..deps import ConfigDep, SessionDep, get_config, session_factory

router = APIRouter(tags=["preferences"])
log = logging.getLogger(__name__)


class PreferencesOut(BaseModel):
    onboarded: bool
    preferences: UserPreferences


@router.get("/preferences", response_model=PreferencesOut)
def get_preferences(s: SessionDep, cfg: ConfigDep) -> PreferencesOut:
    saved = DocumentRepo(s).latest("preferences")
    return PreferencesOut(onboarded=saved is not None, preferences=editable_view(cfg))


def _rescore() -> None:
    from jobradar_orchestrator import CrawlPipeline
    from jobradar_storage import load_effective_config

    with session_factory()() as s:
        n = CrawlPipeline(load_effective_config(s, get_config()), s).score_all()
    log.info("rescored %d jobs after a preferences change", n)


@router.put("/preferences", response_model=PreferencesOut)
def save_preferences(body: UserPreferences, s: SessionDep, bg: BackgroundTasks) -> PreferencesOut:
    data = body.model_dump(mode="json", exclude_none=True)
    try:
        cfg = effective_config(get_config(), data)  # validate the merged result
    except ValidationError as e:
        raise HTTPException(422, e.errors(include_url=False)) from e
    DocumentRepo(s).save("preferences", data, impl="portal")
    s.commit()
    bg.add_task(_rescore)
    return PreferencesOut(onboarded=True, preferences=editable_view(cfg))


class Suggestions(BaseModel):
    name: str | None
    current_title: str | None
    current_level: Level
    years_experience: float | None
    skills: list[str]
    titles: list[str]  # current title first, then related titles, stepping up first
    selected: list[str]  # the subset pre-selected as seed titles
    levels: list[Level]


_YEAR = re.compile(r"(19|20)\d{2}")


@router.post("/preferences/suggest", response_model=Suggestions)
def suggest(s: SessionDep, cfg: ConfigDep) -> Suggestions:
    """Derive a starting profile and targets from the uploaded resume."""
    resume = DocumentRepo(s).latest("resume")
    if resume is None:
        raise HTTPException(404, "upload a resume first")
    m = cfg.modules
    expander = registry.create("title_expander", m.title_expander.impl)
    extractor = registry.create("skill_extractor", m.skill_extractor.impl)
    roles: list[dict[str, Any]] = resume.get("experience") or []
    title = (roles[0].get("title") if roles else None) or resume.get("headline") or None
    info = expander.classify(title) if title else None
    years: float | None = None
    starts = [int(y.group(0)) for r in roles if (y := _YEAR.search(r.get("start", "")))]
    if starts:
        years = float(datetime.now(UTC).year - min(starts))
    skills = extractor.extract(" ".join([resume.get("text", ""), *resume.get("skills", [])]))
    ic = [Level.SENIOR, Level.LEAD, Level.STAFF, Level.PRINCIPAL]
    mgmt = [Level.MANAGER, Level.SENIOR_MANAGER, Level.HEAD, Level.DIRECTOR]
    level = info.level if info else Level.UNKNOWN
    if level in ic:
        i = ic.index(level)
        # one step down for safety, everything above, and the management track from EM up
        levels = ic[max(0, i - 1) :] + mgmt[:3]
        up = [*ic[i + 1 : i + 2], Level.MANAGER, Level.HEAD]
    elif level in mgmt:
        i = mgmt.index(level)
        levels = [*mgmt[max(0, i - 1) :], Level.PRINCIPAL]
        up = mgmt[i + 1 : i + 2]
    else:
        levels, up = [Level.SENIOR, Level.LEAD, Level.STAFF], [Level.LEAD, Level.STAFF]
    titles: list[str] = []
    selected: list[str] = []
    if title:
        stepped_up = [t for t in expander.expand([title], up) if t != title]
        titles = list(dict.fromkeys([title, *stepped_up, *expander.expand([title], levels)]))
        # seed: current title + one title per step up (e.g. Staff Engineer, EM, Head of Eng)
        picked: dict[Level, str] = {}
        for t in stepped_up:
            lvl = expander.classify(t).level
            picked.setdefault(lvl, t)
        selected = [title, *picked.values()]
    return Suggestions(
        name=resume.get("name") or None,
        current_title=title,
        current_level=level,
        years_experience=years,
        skills=skills,
        titles=titles,
        selected=selected,
        levels=levels,
    )


@router.get("/boards/known")
def known_boards() -> dict[str, dict[str, str]]:
    """ats -> board -> company name (the starter list, for watchlist checkboxes)."""
    from jobradar_orchestrator.employers import known_boards as kb

    return kb()


@router.get("/boards/starter")
def starter(cfg: ConfigDep) -> Any:
    """Employers hiring tech roles in MY/SG, grouped, with whether you already watch each."""
    from jobradar_orchestrator.employers import starter_list

    return starter_list(cfg).model_dump()


class BoardCheck(BaseModel):
    ok: bool
    jobs: int = 0
    error: str | None = None
    board: str | None = None  # the board name to save (a pasted URL is turned into one)


@router.get("/boards/verify", response_model=BoardCheck)
def verify_board(
    ats: Literal["greenhouse", "lever", "ashby", "smartrecruiters", "workday", "successfactors"],
    board: str,
) -> BoardCheck:
    """Check a company board token exists before adding it to the watchlist."""
    pattern = (
        r"[A-Za-z0-9._/:-]{1,160}"
        if ats in ("workday", "successfactors")
        else r"[A-Za-z0-9._-]{1,80}"
    )
    if not re.fullmatch(pattern, board):
        return BoardCheck(ok=False, error="invalid board name")
    try:
        if ats == "workday":
            from jobradar_sources_ats.workday import parse_board

            board = "/".join(parse_board(board))
        elif ats == "successfactors":
            from jobradar_sources_ats.successfactors import parse_host

            board = parse_host(board)
        src = registry.create("sources", ats, boards=[board])
        if ats == "smartrecruiters":  # count listings only: full ads cost a request each
            n = sum(1 for c in src.countries for _ in src._list(board, c))
        elif ats in ("workday", "successfactors"):  # one cheap request, no full ads
            n = src.count(board)
        else:
            n = sum(1 for _ in src.fetch_board(board))
    except Exception as e:  # network or 404
        return BoardCheck(ok=False, error=f"not found on {ats} ({type(e).__name__})")
    return BoardCheck(ok=True, jobs=n, board=board)
