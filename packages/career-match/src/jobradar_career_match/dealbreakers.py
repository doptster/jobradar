"""Dealbreakers in a job: contract, on-site only, on-call, heavy travel, company stage or size.
Rules in rules.yaml (`dealbreakers`); the preview evaluates the same rules in JS."""

from __future__ import annotations

import re
from functools import cache

from pydantic import BaseModel

from .rules import load_rules, resume_lines

_SENTENCE = re.compile(r"(?<=[.!?;])\s+")


class Dealbreaker(BaseModel):
    key: str
    label: str
    quote: str  # the title or JD sentence that says so


def dealbreaker_labels() -> dict[str, str]:
    return {k: d["label"] for k, d in load_rules()["dealbreakers"].items()}


@cache
def _rules() -> list[tuple[str, str, re.Pattern[str] | None, re.Pattern[str], re.Pattern[str]]]:
    return [
        (
            k,
            d["label"],
            re.compile(d["title"], re.I) if d.get("title") else None,
            re.compile(d["pattern"], re.I),
            re.compile(d.get("unless") or "$^", re.I),
        )
        for k, d in load_rules()["dealbreakers"].items()
    ]


def dealbreakers(title: str, jd: str) -> list[Dealbreaker]:
    found: dict[str, Dealbreaker] = {}
    for k, label, trx, _, unless in _rules():
        if trx is not None and trx.search(title) and not unless.search(title):
            found[k] = Dealbreaker(key=k, label=label, quote=title.strip()[:200])
    joined = re.sub(r"\s*\n\s*(?=[a-z])", " ", jd)
    for ln in resume_lines(joined):
        for sent in _SENTENCE.split(ln):
            for k, label, _, rx, unless in _rules():
                if k not in found and rx.search(sent) and not unless.search(sent):
                    q = re.sub(r"\s+", " ", sent).strip()
                    found[k] = Dealbreaker(key=k, label=label, quote=q[:200])
    order = list(dealbreaker_labels())
    return sorted(found.values(), key=lambda d: order.index(d.key))
