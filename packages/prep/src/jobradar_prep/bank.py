"""The curated question bank (bank.yaml) and level bands."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from jobradar_core.models import Level, Track
from pydantic import BaseModel

Category = Literal["dsa", "system_design", "behavioural", "leadership"]
Band = Literal["ic_senior", "ic_staff", "manager"]
CATEGORIES: tuple[Category, ...] = ("dsa", "system_design", "behavioural", "leadership")


class BankItem(BaseModel):
    id: str
    category: Category
    title: str
    levels: list[Band]
    minutes: int
    url: str
    source: str = "curated"  # curated | generated (LLM, no URL guarantee)
    # focus themes (focus.yaml) it's for; empty = general practice. Themed items appear only in
    # the prep brief of a job whose description has that theme, never in general plans.
    themes: list[str] = []


@lru_cache
def load_bank() -> tuple[BankItem, ...]:
    data = yaml.safe_load((Path(__file__).parent / "bank.yaml").read_text(encoding="utf-8"))
    return tuple(BankItem.model_validate(d) for d in data)


def band_for(level: Level, track: Track) -> Band:
    if track is Track.MANAGEMENT or level in {
        Level.MANAGER,
        Level.SENIOR_MANAGER,
        Level.HEAD,
        Level.DIRECTOR,
        Level.VP,
        Level.CXO,
    }:
        return "manager"
    if level in {Level.STAFF, Level.PRINCIPAL}:
        return "ic_staff"
    return "ic_senior"


#: Share of prep time per category for each band (sums to 1).
MIX: dict[Band, dict[Category, float]] = {
    "ic_senior": {"dsa": 0.40, "system_design": 0.30, "behavioural": 0.20, "leadership": 0.10},
    "ic_staff": {"dsa": 0.20, "system_design": 0.40, "behavioural": 0.15, "leadership": 0.25},
    "manager": {"dsa": 0.05, "system_design": 0.25, "behavioural": 0.30, "leadership": 0.40},
}
