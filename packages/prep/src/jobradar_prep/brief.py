"""A per-job prep brief: what the loop looks like at this level, what this job's description
says to prepare for, the gaps in your resume to have a story for, and practice items.

Deterministic (rules in focus.yaml + the curated bank); no LLM needed.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from jobradar_core.models import FitScore, Job, Level
from pydantic import BaseModel, Field

from .bank import CATEGORIES, MIX, BankItem, band_for, load_bank

_SENT = re.compile(r"(?<=[.!?;])\s+|\n+")


class Focus(BaseModel):
    label: str
    why: str | None  # the JD sentence that triggered it
    prepare: list[str]


class PrepBrief(BaseModel):
    band: str
    loop: str  # label
    rounds: str  # what the rounds usually are
    mix: dict[str, float]  # share of prep time per category, tuned to this JD
    focus: list[Focus] = Field(default_factory=list)  # from the JD's content
    stories: list[str] = Field(default_factory=list)  # what the JD asks that your resume lacks
    brush_up: list[str] = Field(default_factory=list)  # listed skills not in your resume
    practice: list[BankItem] = Field(default_factory=list)


@lru_cache
def load_focus() -> dict[str, Any]:
    return dict(yaml.safe_load((Path(__file__).parent / "focus.yaml").read_text(encoding="utf-8")))


def _sentences(text: str) -> list[str]:
    return [s.strip(" -•*\t") for s in _SENT.split(text) if len(s.strip()) > 20]


def prep_brief(job: Job, fit: FitScore | None, max_themes: int = 4) -> PrepBrief:
    rules = load_focus()
    band = band_for(job.level, job.track)
    sents = _sentences(job.description)
    role = (fit.role if fit else None) or {}
    demands: list[dict[str, Any]] = role.get("demands", [])

    # 1. themes from the JD (and the job's specialty), strongest first
    hits: list[tuple[int, str, str | None]] = []
    for key, th in rules["themes"].items():
        rx = re.compile(th["pattern"], re.I)
        matched = [s for s in sents if rx.search(s)]
        if matched or (fit and fit.specialty == key):
            boost = 2 if fit and fit.specialty == key else 0
            hits.append((len(matched) + boost, key, matched[0] if matched else None))
    hits.sort(key=lambda h: -h[0])
    focus = [
        Focus(
            label=rules["themes"][k]["label"],
            why=_short(why) if why else None,
            prepare=rules["themes"][k]["prepare"],
        )
        for _, k, why in hits[:max_themes]
    ]

    # 2. what the role asks for: weigh the mix, and stories for what your resume doesn't show
    mix = dict(MIX[band])
    stories: list[str] = []
    for d in demands:
        sig = rules["signals"].get(d.get("signal", ""))
        if not sig:
            continue
        mix[sig["category"]] = mix.get(sig["category"], 0) + 0.05
        if not d.get("resume_line"):
            stories.append(sig["prepare"])
    total = sum(mix.values()) or 1
    mix = {c: round(mix[c] / total, 2) for c in CATEGORIES}

    # 3. listed skills your resume doesn't show (fit gaps that are plain skill names)
    brush = [g for g in (fit.gaps if fit else []) if len(g) <= 30 and "(" not in g][:8]

    # 4. practice: one item per theme of this job first (at most 3), then the bank items for
    #    this band, heaviest categories first. A lead role prefers staff-level items, so it
    #    gets "LRU cache" and staff leadership reading rather than warm-ups.
    bands = [band, "ic_staff"] if band == "ic_senior" and job.level is Level.LEAD else [band]
    pool = sorted(
        (i for i in load_bank() if any(b in i.levels for b in bands)),
        key=lambda i: next(n for n, b in enumerate(reversed(bands)) if b in i.levels),
    )
    practice: list[BankItem] = []
    for _, key, _ in hits[:max_themes]:
        if any(key in i.themes for i in practice):
            continue  # covered by an item picked for an earlier theme (frontend, fullstack)
        item = next((i for i in pool if key in i.themes), None)
        if item and len(practice) < 3:
            practice.append(item)
    themed = bool(practice)  # then one per category, so every category still gets one
    for cat in sorted(CATEGORIES, key=lambda c: -mix[c]):
        items = [i for i in pool if i.category == cat and not i.themes and i not in practice]
        practice += items[: 2 if mix[cat] >= 0.25 and not themed else 1]
    b = rules["bands"][band]
    return PrepBrief(
        band=band,
        loop=b["label"],
        rounds=b["rounds"],
        mix=mix,
        focus=focus,
        stories=stories[:5],
        brush_up=brush,
        practice=practice[:7],
    )


def _short(s: str, n: int = 160) -> str:
    s = re.sub(r"\s+", " ", s).strip()
    return s[:n] + ("…" if len(s) > n else "")
