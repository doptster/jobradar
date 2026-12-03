"""What the market asks that your resume doesn't show: across your best matches, the
responsibilities and skills that keep coming up as gaps, with an example from a job and the
resume line closest to it (the one to strengthen)."""

from __future__ import annotations

import re
from collections import defaultdict

from jobradar_core.models import FitScore, Job
from pydantic import BaseModel

_TOK = re.compile(r"[a-z0-9+#]+")
_DATES = re.compile(r"\b(19|20)\d{2}\s*(-|–|to)\s*((19|20)\d{2}|present|now|current)\b", re.I)  # noqa: RUF001


class GapRow(BaseModel):
    kind: str  # responsibility | skill
    label: str
    count: int  # how many of your top jobs ask for it without your resume showing it
    of: int
    example: str  # a JD line (responsibility) or a job title (skill) that asks for it
    resume_line: str | None  # the resume line closest to it: strengthen this one
    suggestion: str


class ResumeGaps(BaseModel):
    jobs: int
    rows: list[GapRow]


def _toks(s: str) -> set[str]:
    return set(_TOK.findall(s.lower()))


def _closest(text: str, resume_lines: list[str]) -> str | None:
    t = _toks(text)
    best, score = None, 0.0
    for ln in resume_lines:
        r = _toks(ln)
        if not r:
            continue
        j = len(t & r) / len(t | r)
        if j > score:
            best, score = ln, j
    return best if score >= 0.08 else None


def _lines(resume_text: str) -> list[str]:
    out = []
    for raw in resume_text.splitlines():
        ln = re.sub(r"^[\s•●▪◦\-*–·]+", "", raw).strip()  # noqa: RUF001 (bullet characters)
        # bullets, not headings, contact details or role lines ("Lead Engineer at X 2021 - 2024")
        if len(ln) >= 25 and not _DATES.search(ln):
            out.append(ln)
    return out


def resume_gaps(
    scored: list[tuple[Job, FitScore | None]], resume_text: str, top: int = 30, rows: int = 8
) -> ResumeGaps:
    shown = sorted(
        ((j, f) for j, f in scored if f is not None and not f.hidden), key=lambda p: -p[1].score
    )[:top]
    lines = _lines(resume_text)
    resp: dict[str, list[str]] = defaultdict(list)  # label -> JD lines
    skills: dict[str, list[str]] = defaultdict(list)  # skill -> job titles
    for job, fit in shown:
        for d in (fit.role or {}).get("demands", []):
            if not d.get("resume_line"):
                resp[d["label"]].append(d["jd_line"])
        for g in dict.fromkeys(fit.gaps):  # skill names only, once per job
            if len(g) <= 30 and "(" not in g:
                skills[g].append(job.title)
    out: list[GapRow] = []
    for label, jd_lines in sorted(resp.items(), key=lambda kv: -len(kv[1]))[:rows]:
        line = _closest(" ".join([label, *jd_lines[:3]]), lines)
        out.append(
            GapRow(
                kind="responsibility",
                label=label,
                count=len(jd_lines),
                of=len(shown),
                example=jd_lines[0],
                resume_line=line,
                suggestion=f"Strengthen this line to show {label}, with a number if you can."
                if line
                else f"Add a bullet that shows {label}: what you did and the result.",
            )
        )
    for skill, titles in sorted(skills.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:rows]:
        line = _closest(skill, lines)
        out.append(
            GapRow(
                kind="skill",
                label=skill,
                count=len(titles),
                of=len(shown),
                example=titles[0],
                resume_line=line,
                suggestion=f"If you've used {skill}, name it on this line."
                if line
                else f"If you've used {skill}, add it to a bullet or your skills list.",
            )
        )
    return ResumeGaps(jobs=len(shown), rows=out)
