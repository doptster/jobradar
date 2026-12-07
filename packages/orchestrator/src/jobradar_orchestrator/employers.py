"""The starter list: employers hiring tech roles in Malaysia and Singapore, each with a job
board JobRadar can read (data in employers.yaml, checked live)."""

from __future__ import annotations

from functools import cache
from pathlib import Path
from typing import Any

import yaml
from jobradar_core.config import AppConfig
from jobradar_core.models import company_key
from pydantic import BaseModel

ATS = ("greenhouse", "lever", "ashby", "smartrecruiters", "workday", "successfactors")


class Employer(BaseModel):
    name: str
    ats: str
    board: str
    countries: list[str]
    group: str
    open: int | None = None  # MY/SG jobs on the board when last checked
    watched: bool = False


class StarterList(BaseModel):
    checked: str
    groups: dict[str, str]
    employers: list[Employer]


@cache
def _raw() -> dict[str, Any]:
    return dict(
        yaml.safe_load((Path(__file__).parent / "employers.yaml").read_text(encoding="utf-8"))
    )


def watched_boards(cfg: AppConfig) -> set[tuple[str, str]]:
    """(ats, board) pairs on your watchlist; boards compared case-insensitively."""
    out: set[tuple[str, str]] = set()
    for key, sc in cfg.sources.items():
        for b in sc.model_dump().get("boards") or []:
            out.add(((sc.impl or key), str(b).lower()))
    return out


def starter_list(cfg: AppConfig | None = None) -> StarterList:
    raw = _raw()
    mine = watched_boards(cfg) if cfg else set()
    emps = [Employer.model_validate(e) for e in raw["employers"]]
    for e in emps:
        e.watched = (e.ats, e.board.lower()) in mine
    return StarterList(checked=str(raw["checked"]), groups=raw["groups"], employers=emps)


def known_boards() -> dict[str, dict[str, str]]:
    """ats -> board -> company name, for the watchlist checkboxes and board names."""
    out: dict[str, dict[str, str]] = {a: {} for a in ATS}
    for e in starter_list().employers:
        out[e.ats][e.board] = e.name
    return out


def starter_by_company() -> dict[str, Employer]:
    return {company_key(e.name): e for e in starter_list().employers}
