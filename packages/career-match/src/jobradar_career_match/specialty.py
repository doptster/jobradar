"""Specialty: what kind of engineering a job or a resume is (backend, QA/test, mobile…).

Rules come from rules.yaml (`specialties`, `specialty_rules`); the preview runs the same logic.
"""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel

from .role import jd_lines
from .rules import DATE_RANGE, load_rules, resume_lines


class JobSpecialty(BaseModel):
    primary: str | None  # None = can't tell (treated as neutral)
    scores: dict[str, int]
    title_hits: list[str]


class ResumeSpecialty(BaseModel):
    key: str
    label: str
    points: int
    share: float
    evidence: str  # first resume line that counted


def _rx() -> dict[str, tuple[re.Pattern[str], re.Pattern[str]]]:
    return {
        k: (re.compile(s["title"], re.I), re.compile(s["jd"], re.I))
        for k, s in load_rules()["specialties"].items()
    }


def specialty_labels() -> dict[str, str]:
    return {k: s["label"] for k, s in load_rules()["specialties"].items()}


def job_specialty(title: str, jd: str) -> JobSpecialty:
    cfg = load_rules()["specialty_rules"]
    rx, lines = _rx(), jd_lines(jd)
    scores: dict[str, int] = {}
    hits: list[str] = []
    for k, (t, j) in rx.items():
        th = bool(t.search(title))
        if th:
            hits.append(k)
        n = 3 * th + sum(1 for ln in lines if j.search(ln))
        if n:
            scores[k] = n
    order = list(rx)

    def best(ks: list[str]) -> str:
        return max(ks, key=lambda k: (scores[k], -order.index(k)))

    primary: str | None = None
    if hits:
        primary = best(hits)
    elif scores:
        specs = load_rules()["specialties"]
        ks = [k for k in scores if not specs[k].get("title_only")]
        total = sum(scores.values())
        top = best(ks) if ks else None  # a title_only specialty never wins on the JD alone
        if top and scores[top] >= cfg["min_points"] and scores[top] / total >= cfg["min_share"]:
            primary = top
    return JobSpecialty(primary=primary, scores=scores, title_hits=hits)


def resume_specialties(text: str) -> list[ResumeSpecialty]:
    """Specialties your resume shows, strongest first. Title lines (with dates, or the
    first three lines) count 3; any other line that mentions the specialty counts 1."""
    rx, labels = _rx(), specialty_labels()
    pts: dict[str, int] = {}
    ev: dict[str, str] = {}
    ev_listy: dict[str, bool] = {}
    for i, ln in enumerate(resume_lines(text)):
        title_line = i < 3 or bool(DATE_RANGE.search(ln))
        for k, (t, j) in rx.items():
            w = 3 if title_line and t.search(ln) else 1 if (t.search(ln) or j.search(ln)) else 0
            if w:
                pts[k] = pts.get(k, 0) + w
                # quote a role or bullet line rather than a comma-separated skills list
                listy = ln.count(",") >= 3
                if k not in ev or (ev_listy.get(k) and not listy):
                    ev[k], ev_listy[k] = ln, listy
    total = sum(pts.values()) or 1
    order = list(rx)
    out = [
        ResumeSpecialty(
            key=k, label=labels[k], points=p, share=round(p / total, 3), evidence=ev[k][:120]
        )
        for k, p in sorted(pts.items(), key=lambda kv: (-kv[1], order.index(kv[0])))
    ]
    return out


def yours(specs: list[ResumeSpecialty]) -> list[str]:
    cfg = load_rules()["specialty_rules"]
    return [
        s.key
        for s in specs
        if s.share >= cfg["resume_share"] and s.points >= cfg["resume_min_points"]
    ]


def default_wanted(mine: list[str]) -> set[str]:
    """Specialties defaulted to "want": yours plus their `adjacent` ones (all, if none)."""
    specs = load_rules()["specialties"]
    if not mine:
        return set(specs)
    return set(mine) | {a for k in mine for a in specs[k].get("adjacent", [])}


def specialty_settings() -> dict[str, Any]:
    return dict(load_rules()["specialty_rules"])
