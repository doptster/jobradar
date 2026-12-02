"""Work authorisation limits in a job description: citizens/PR only, no visa sponsorship,
prefers local candidates. Rules in rules.yaml (`work_auth`); the preview uses the app's result.
"""

from __future__ import annotations

import re

from pydantic import BaseModel

from .rules import load_rules, resume_lines

_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")


class WorkAuth(BaseModel):
    flag: str  # citizen_pr_only | no_sponsorship | prefers_local
    label: str
    quote: str  # the JD sentence that says so


def work_auth_labels() -> dict[str, str]:
    return {k: f["label"] for k, f in load_rules()["work_auth"]["flags"].items()}


def work_auth(jd: str, country: str) -> WorkAuth | None:
    """The strictest work-authorisation limit the JD states, or None. Only for the countries
    in rules.yaml (Singapore today)."""
    cfg = load_rules()["work_auth"]
    if country not in cfg["countries"]:
        return None
    flags = [
        (k, re.compile(f["pattern"], re.I), re.compile(f["unless"], re.I), f["label"])
        for k, f in cfg["flags"].items()
    ]
    found: dict[str, str] = {}
    joined = re.sub(r"\s*\n\s*(?=[a-z])", " ", jd)  # re-join sentences wrapped mid-line
    for ln in resume_lines(joined):
        for sent in _SENTENCE.split(ln):
            for k, rx, unless, _ in flags:
                if rx.search(sent) and not unless.search(sent):
                    found.setdefault(k, sent)
                    break
    for k in cfg["strictness"]:
        if k in found:
            q = re.sub(r"\s+", " ", found[k]).strip()
            return WorkAuth(flag=k, label=cfg["flags"][k]["label"], quote=q[:200])
    return None
