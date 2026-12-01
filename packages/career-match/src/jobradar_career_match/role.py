"""RoleMatch: compare a resume with one job description (responsibilities, nature,
domain, wording). Rules come from rules.yaml; the browser preview runs the same logic.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any

from pydantic import BaseModel, Field

from .rules import DATE_RANGE, load_rules, resume_lines

ROLE_VERSION = "0.2.0"
NEUTRAL = 0.7  # score for a part the JD gives no evidence on
_TOKEN = re.compile(r"[a-z][a-z0-9+#.]*[a-z0-9+#]|[a-z]")


class Demand(BaseModel):
    signal: str
    label: str
    jd_line: str
    resume_line: str | None  # None = not shown in your resume


class RoleMatch(BaseModel):
    score: float = Field(ge=0, le=1)
    parts: dict[str, float]  # responsibilities, nature, domain, wording (0..1)
    demands: list[Demand]
    jd_mgmt: float  # share of the JD's demands that are people/strategy management
    resume_mgmt: float
    jd_domains: list[str]
    resume_domains: list[str]
    reasons: list[str]
    gaps: list[str]
    impl: str = f"role@{ROLE_VERSION}"


def tokens(text: str) -> list[str]:
    stop = set(load_rules()["stopwords"])
    return [t for t in _TOKEN.findall(text.lower()) if t not in stop and len(t) > 1]


def fit_idf(docs: list[str]) -> dict[str, float]:
    df: Counter[str] = Counter()
    for d in docs:
        df.update(set(tokens(d)))
    n = len(docs)
    return {t: math.log((1 + n) / (1 + c)) + 1 for t, c in df.items()}


def cosine(a: str, b: str, idf: dict[str, float]) -> float:
    va, vb = Counter(tokens(a)), Counter(tokens(b))
    wa = {t: c * idf.get(t, 1.0) for t, c in va.items()}
    wb = {t: c * idf.get(t, 1.0) for t, c in vb.items()}
    dot = sum(w * wb.get(t, 0.0) for t, w in wa.items())
    na = math.sqrt(sum(w * w for w in wa.values()))
    nb = math.sqrt(sum(w * w for w in wb.values()))
    return dot / (na * nb) if na and nb else 0.0


_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")


def jd_lines(text: str) -> list[str]:
    """JD sentences about the role: lines split into sentences, boilerplate dropped."""
    skip = re.compile(load_rules()["jd_boilerplate"], re.I)
    out = []
    for ln in resume_lines(text):
        out += [s for s in _SENTENCE.split(ln) if len(s) >= 3 and not skip.search(s)]
    return out


def _signal_lines(text: str, jd: bool = False) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    ls = jd_lines(text) if jd else resume_lines(text)
    for key, sig in load_rules()["signals"].items():
        rx = re.compile(sig["pattern"], re.I)
        hits = [ln for ln in ls if rx.search(ln) and not DATE_RANGE.fullmatch(ln)]
        if hits:
            out[key] = hits
    return out


def _mgmt_share(sig: dict[str, list[str]]) -> float:
    mgmt = set(load_rules()["management_signals"])
    total = sum(len(v) for v in sig.values())
    return sum(len(v) for k, v in sig.items() if k in mgmt) / total if total else 0.0


def domains_in(text: str, min_hits: int = 1) -> list[str]:
    """Domains whose pattern matches at least `min_hits` lines of `text`."""
    ls = text.splitlines()
    return [
        k
        for k, d in load_rules()["domains"].items()
        if sum(1 for ln in ls if re.search(d["pattern"], ln, re.I)) >= min_hits
    ]


def _short(s: str, n: int = 90) -> str:
    s = re.sub(r"\s+", " ", s).strip()
    return s[:n] + ("…" if len(s) > n else "")


def compare(
    resume_text: str, jd_text: str, idf: dict[str, float], wording_ceiling: float = 0.35
) -> RoleMatch:
    """`wording_ceiling`: cosine treated as a full match; the orchestrator passes the best
    resume↔JD cosine in the crawl, so wording reads as "relative to your best match"."""
    rules = load_rules()
    labels = {k: v["label"] for k, v in rules["signals"].items()}
    jd_sig, cv_sig = _signal_lines(jd_text, jd=True), _signal_lines(resume_text)

    # 1. responsibilities: each signal the JD asks for, matched to a resume line
    demands = [
        Demand(
            signal=k,
            label=labels[k],
            jd_line=_short(lines[0]),
            resume_line=_short(cv_sig[k][0]) if k in cv_sig else None,
        )
        for k, lines in sorted(jd_sig.items(), key=lambda kv: -len(kv[1]))
    ]
    weights = {d.signal: len(jd_sig[d.signal]) for d in demands}
    covered = sum(weights[d.signal] for d in demands if d.resume_line)
    # few demands = weak evidence: shrink toward neutral (one pseudo-demand at NEUTRAL)
    resp = (covered + NEUTRAL) / (sum(weights.values()) + 1) if demands else NEUTRAL

    # 2. nature: how much of the role is people/strategy management vs hands-on
    jd_m, cv_m = _mgmt_share(jd_sig), _mgmt_share(cv_sig)
    raw = 1 - min(1.0, abs(jd_m - cv_m) / 0.6)
    conf = min(1.0, sum(len(v) for v in jd_sig.values()) / 3)  # 3+ JD signal lines = trusted
    nature = conf * raw + (1 - conf) * NEUTRAL

    # 3. domain
    jd_d = domains_in("\n".join(jd_lines(jd_text)), int(rules["jd_domain_min_hits"]))
    cv_d = domains_in(resume_text)
    if not jd_d:
        dom = NEUTRAL
    elif set(jd_d) & set(cv_d):
        dom = 1.0
    elif any(a in cv_d for d in jd_d for a in rules["domains"][d]["adjacent"]):
        dom = 0.6
    else:
        dom = 0.3

    # 4. wording similarity (TF-IDF cosine)
    wording = min(1.0, cosine(resume_text, jd_text, idf) / wording_ceiling)

    parts = {"responsibilities": resp, "nature": nature, "domain": dom, "wording": wording}
    w = rules["role_weights"]
    score = sum(w[k] * v for k, v in parts.items()) / sum(w.values())

    reasons: list[str] = []
    gaps: list[str] = []
    if demands:
        n_cov = sum(1 for d in demands if d.resume_line)
        reasons.append(
            f"Responsibilities: your resume shows {n_cov} of {len(demands)} the job asks for"
        )
    for d in demands:
        if not d.resume_line:
            gaps.append(f"{d.label.capitalize()} (the job says: “{_short(d.jd_line, 70)}”)")
    if conf >= 1:
        pj, pc = round(jd_m * 100), round(cv_m * 100)
        msg = f"This role is ~{pj}% people/strategy management; your resume reads ~{pc}%"
        (reasons if nature >= 0.6 else gaps).append(msg)
    names = {k: d["label"] for k, d in rules["domains"].items()}
    if jd_d:
        if dom == 1.0:
            shared = [names[x] for x in jd_d if x in cv_d]
            reasons.append("Same domain: " + ", ".join(shared))
        elif dom == 0.6:
            reasons.append("Adjacent domain: " + ", ".join(names[x] for x in jd_d))
        else:
            gaps.append("New domain for you: " + ", ".join(names[x] for x in jd_d))
    return RoleMatch(
        score=round(score, 3),
        parts={k: round(v, 3) for k, v in parts.items()},
        demands=demands,
        jd_mgmt=round(jd_m, 3),
        resume_mgmt=round(cv_m, 3),
        jd_domains=jd_d,
        resume_domains=cv_d,
        reasons=reasons,
        gaps=gaps,
    )


def wording_ceiling(resume_text: str, descriptions: list[str], idf: dict[str, float]) -> float:
    """The best resume↔JD cosine across the crawl (floor 0.05), used to scale wording."""
    best = max((cosine(resume_text, d, idf) for d in descriptions if d.strip()), default=0.0)
    return max(0.05, best)


def role_settings() -> dict[str, Any]:
    r = load_rules()
    return {"share": float(r["role_share"]), "weights": r["role_weights"]}
