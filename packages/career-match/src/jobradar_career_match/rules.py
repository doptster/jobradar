"""RulesCareerMatcher: implements `jobradar_core.contracts.CareerMatcher`.

Reads evidence from the resume text line by line (rules in rules.yaml), then scores each
target title: 30% years of experience vs what the level usually expects, 70% weighted
evidence signals (leadership, architecture, cross-team scope, hiring, strategy...).
Every reason quotes the resume line it came from; every gap names what's missing.
The browser preview runs the same rules.yaml in JavaScript.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from jobradar_core.models import Level, TitleFit, Track

MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+"
DATE_RANGE = re.compile(
    rf"(?:{MONTH})?((?:19|20)\d{{2}})\s*(?:-|–|—|to)\s*(?:{MONTH})?((?:19|20)\d{{2}}|present|current|now)",
    re.I,
)
# Rough equivalence of IC and management levels, for "step down" / "stretch" notes.
SENIORITY = {
    "junior": 0,
    "mid": 1,
    "senior": 2,
    "lead": 3,
    "staff": 4,
    "manager": 4,
    "principal": 5,
    "senior_manager": 5,
    "head": 6,
    "director": 7,
    "vp": 8,
    "cxo": 9,
}


@lru_cache
def load_rules() -> dict[str, Any]:
    rules: dict[str, Any] = yaml.safe_load(
        (Path(__file__).parent / "rules.yaml").read_text(encoding="utf-8")
    )
    return rules


def resume_lines(text: str) -> list[str]:
    out = []
    for raw in text.splitlines():
        ln = re.sub(r"^[\s•●▪◦\-*–·]+", "", raw).strip()
        if len(ln) >= 3:
            out.append(ln)
    return out


def years_of_experience(text: str, today: date | None = None) -> float | None:
    starts = [int(m.group(1)) for m in DATE_RANGE.finditer(text)]
    if not starts:
        return None
    year = (today or date.today()).year
    return float(max(0, year - min(starts)))


def current_title(lines: list[str]) -> str | None:
    """Text before the first date range (the most recent role, by resume convention)."""
    for ln in lines:
        m = DATE_RANGE.search(ln)
        if m:
            head = ln[: m.start()].strip(" ,|-–—(")
            head = re.split(r"\s+(?:at|@|\||,|-|–|—)\s+", head, maxsplit=1)[0].strip()
            if head:
                return head
    return None


def level_of(title: str | None) -> str:
    if not title:
        return "unknown"
    for level, pattern in load_rules()["levels"]:
        if re.search(pattern, title, re.I):
            return str(level)
    return "unknown"


@dataclass
class Evidence:
    years: float | None
    current_title: str | None
    current_level: str
    signals: dict[str, list[str]] = field(default_factory=dict)  # signal -> quoted lines
    skills: list[str] = field(default_factory=list)


def extract_evidence(
    text: str,
    skills_vocab: dict[str, list[str]] | list[str] | None = None,
    today: date | None = None,
) -> Evidence:
    rules = load_rules()
    lines = resume_lines(text)
    signals: dict[str, list[str]] = {}
    for key, sig in rules["signals"].items():
        rx = re.compile(sig["pattern"], re.I)
        hits = [ln for ln in lines if rx.search(ln) and not DATE_RANGE.fullmatch(ln)]
        if hits:
            signals[key] = hits
    title = current_title(lines)
    skills: list[str] = []
    if isinstance(skills_vocab, dict):
        for skill, aliases in skills_vocab.items():
            rx = re.compile(r"(?<![\w.+#-])(" + "|".join(aliases) + r")(?![\w+#-])", re.I)
            if rx.search(text):
                skills.append(skill)
    elif skills_vocab:
        low = text.lower()
        skills = [s for s in skills_vocab if s.lower() in low]
    return Evidence(
        years=years_of_experience(text, today),
        current_title=title,
        current_level=level_of(title),
        signals=signals,
        skills=skills,
    )


def _quote(s: str, n: int = 110) -> str:
    s = re.sub(r"\s+", " ", s).strip()
    return f"“{s[:n]}{'…' if len(s) > n else ''}”"


def score_titles(ev: Evidence) -> list[TitleFit]:
    rules = load_rules()
    labels = {k: v["label"] for k, v in rules["signals"].items()}
    cur = SENIORITY.get(ev.current_level)
    out: list[TitleFit] = []
    for level, t in rules["targets"].items():
        need = float(t["min_years"])
        if ev.years is None:
            years_score = 0.5
            reasons, gaps = [], ["Couldn't read dates from your resume; add start-end years"]
        elif ev.years >= need:
            years_score = 1.0
            reasons, gaps = [f"{ev.years:.0f} years of experience (usually {need:.0f}+)"], []
        else:
            years_score = ev.years / need
            reasons, gaps = [], [f"Usually {need:.0f}+ years; your resume shows {ev.years:.0f}"]
        weights: dict[str, float] = t["weights"]
        got = 0.0
        quoted: set[str] = set()
        for sig, w in sorted(weights.items(), key=lambda kv: -kv[1]):
            hits = ev.signals.get(sig, [])
            strength = 1.0 if len(hits) >= 2 else 0.6 if hits else 0.0
            got += w * strength
            if hits:
                line = next((h for h in hits if h not in quoted), hits[0])  # vary the quotes
                quoted.add(line)
                reasons.append(f"{labels[sig].capitalize()}: {_quote(line)}")
            elif w >= 0.15:
                gaps.append(f"No clear evidence of {labels[sig]}")
        signal_score = got / (sum(weights.values()) or 1)
        score = 30 * years_score + 70 * signal_score
        note = None
        tgt = SENIORITY[level]
        if cur is not None and tgt < cur:
            score = min(score, 75.0)
            note = "a step below your current level"
        elif cur is not None and tgt >= cur + 2:
            score *= 0.85  # evidence on paper rarely covers a two-step jump
            note = "a stretch: two or more steps up"
        titles = list(t["titles"])
        out.append(
            TitleFit(
                title=titles[0],
                alt_titles=titles[1:],
                level=Level(level),
                track=Track.MANAGEMENT if t["track"] == "management" else Track.IC,
                score=round(score, 1),
                reasons=reasons[:5],
                gaps=gaps[:4],
                note=note,
                impl=f"rules@{rules['version']}",
            )
        )
    return sorted(out, key=lambda f: -f.score)


class RulesCareerMatcher:
    name = "rules"
    version = load_rules()["version"]

    def __init__(self, **_: object) -> None:
        pass

    def match(self, resume: dict[str, object], skills_vocab: Any = None) -> list[TitleFit]:
        text = str(resume.get("text") or "")
        if not text:  # structured-only resume: rebuild text from parts
            parts: list[str] = [str(resume.get("headline", "")), str(resume.get("summary", ""))]
            for r in resume.get("experience", []) or []:  # type: ignore[attr-defined]
                parts.append(
                    f"{r.get('title', '')} at {r.get('company', '')} "
                    f"{r.get('start', '')} - {r.get('end', '')}"
                )
                parts += list(r.get("bullets", []))
            text = "\n".join(parts)
        return score_titles(extract_evidence(text, skills_vocab))
