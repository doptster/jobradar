"""Mock interview for one application: 5 questions, typed answers, graded against a rubric.

Questions come from the role match (what the job asks that your resume doesn't show first),
then one about a line of your own resume (interviewers dig into what you claim), then the
role's nature, then generic ones (rules in mock.yaml; no LLM needed to pick them).
`focus="resume"` makes every question a deep dive into your resume.

In Claude Desktop each question gets up to 2 follow-ups before it's graded, like a real
interviewer; they're kept with the grade, and the rubric's `depth` grades how the answer held
up under them.
Grading needs an LLM: a 1-5 score, what worked, what's missing, and a stronger answer built
only from your resume and what you wrote. A stronger answer that adds facts from neither is
dropped, and you're told why.

The grader is either JobRadar's own LLM (`grade_answer`, needs a key) or Claude Desktop through
the MCP server (`make_grade` with its verdict, on your Claude plan). Both go through
`make_grade`, so the same rubric bounds and the same resume-only check apply.
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Callable
from datetime import datetime
from functools import cache
from pathlib import Path
from typing import Any

import yaml
from jobradar_core.contracts import LLMMessage, LLMProvider
from jobradar_core.models import Job, utcnow
from pydantic import BaseModel, Field

from .bank import Category

VERSION = "0.1.0"
# (text, facts it may use, skills) -> claims not found in those facts
ClaimCheck = Callable[[str, str, list[str]], list[str]]


class MockQuestion(BaseModel):
    question: str
    category: Category
    proves: str  # what a good answer shows, e.g. "hiring and growing teams"
    gap: bool = False  # the job asks for it and your resume doesn't show it yet
    jd_line: str | None = None
    resume_line: str | None = None  # the resume line a deep-dive question is about


class FollowUp(BaseModel):
    question: str
    answer: str


class Grade(BaseModel):
    answer: str
    score: int = Field(ge=1, le=5)
    worked: list[str]
    missing: list[str]
    stronger: str | None  # None when it had to be dropped
    note: str | None = None  # why the stronger answer was dropped
    at: datetime
    by: str | None = None  # who graded it: None = JobRadar's LLM, "claude" = Claude via MCP
    follow_ups: list[FollowUp] = []  # the interviewer's follow-ups and your answers


class MockSession(BaseModel):
    id: str
    application_id: str
    created_at: datetime
    questions: list[MockQuestion]
    grades: dict[int, Grade] = {}  # question index -> grade
    focus: str = "mixed"  # "mixed" or "resume" (every question about a line of your resume)
    impl: str = f"mock@{VERSION}"

    @property
    def done(self) -> bool:
        return len(self.grades) == len(self.questions)


@cache
def rules() -> dict[str, Any]:
    return dict(yaml.safe_load((Path(__file__).parent / "mock.yaml").read_text(encoding="utf-8")))


def _skill_gap_questions(job: Job, skill_gaps: list[str], room: int) -> list[MockQuestion]:
    """Questions about skills the job lists and the resume doesn't show: skills with their own
    question first (in the job's order), then one language, unless the job offers it as one
    of several options ("Python, Java or Node.js")."""
    r = rules()
    by_skill: dict[str, dict[str, str]] = r["by_skill"]
    sents = [s.strip() for s in re.split(r"(?<=[.!?;])\s+|\n+", job.description) if s.strip()]
    skills = [g.lower() for g in skill_gaps if len(g) <= 30 and "(" not in g]
    skills.sort(key=lambda s: s not in by_skill)  # stable: keeps the job's order within each
    out: list[MockQuestion] = []
    language_asked = False
    for skill in skills:
        if len(out) >= room:
            break
        if skill in by_skill:
            q, pattern = by_skill[skill], by_skill[skill]["pattern"]
            ask, category = q["ask"], q["category"]
        elif skill in r["languages"] and not language_asked:
            pattern = rf"(?<![\w+#]){re.escape(skill)}(?![\w+#])"
            hit = next((s for s in sents if re.search(pattern, s, re.I)), "")
            if re.search(r"\bor\b|/", hit, re.I):
                continue  # one of several options: not a real gap
            language_asked = True
            ask, category = r["language_ask"].format(skill=_display(skill)), "behavioural"
        else:
            continue
        line = next((s for s in sents if re.search(pattern, s, re.I)), None)
        out.append(
            MockQuestion(
                question=ask,
                category=category,
                proves=f"{_display(skill)} (the job lists it; your resume doesn't show it)",
                gap=True,
                jd_line=(line[:157] + "…") if line and len(line) > 160 else line,
            )
        )
    return out


def _display(skill: str) -> str:
    names = {"typescript": "TypeScript", "llm": "LLMs", "go": "Go", "kafka": "Kafka"}
    return names.get(skill, skill[:1].upper() + skill[1:] if len(skill) > 3 else skill.upper())


# \ufffd: a bullet a PDF extractor couldn't map
_BULLET = re.compile(r"^\s*(?:[-*\u2022\u25aa\u25e6\u00b7\uf0b7\ufffd]|\d{1,2}[.)])\s+")
_METRIC = re.compile(
    r"(?:[$\u20ac\u00a3]|\b(?:RM|S\$|SGD|MYR|USD)\s?)?\d[\d,.]*\s?"
    r"(?:%|x\b|\u00d7|times\b|ms\b|(?:(?:k|m|million|billion)\b\s?)?"
    r"(?:users|customers|merchants|requests|transactions|orders)\b|k\b|m\b|million\b|billion\b)",
    re.I,
)


def resume_lines(resume_text: str) -> list[str]:
    """Lines of the resume an interviewer would dig into: achievements, not headings or
    contact details."""
    joined: list[str] = []
    for raw in resume_text.splitlines():
        t = raw.strip()
        if joined and t[:1].islower():  # a wrapped line (PDF text): part of the line above
            joined[-1] = f"{joined[-1].rstrip()} {t}"
        elif t:
            joined.append(raw)
    out: list[str] = []
    for raw in joined:
        bulleted = bool(_BULLET.match(raw))
        line = _BULLET.sub("", raw).strip().rstrip(".;")
        if not 40 <= len(line) <= 300 or len(line.split()) < 6:
            continue
        if re.search(r"@|https?://|www\.|\+?\d[\d\s-]{7,}\d", line):
            continue  # contact details
        if bulleted or _METRIC.search(line):
            out.append(line)
    return out


def resume_questions(job: Job, resume_text: str, n: int) -> list[MockQuestion]:
    """Deep-dive questions about your own resume lines: ones with a number, about the job's
    skills, or about something you led or built come first; earlier (more recent) lines win
    ties."""
    if n <= 0:
        return []
    r = rules()["resume"]
    skills = [s.lower() for s in job.skills if len(s) > 1]

    def score(i: int, line: str) -> float:
        low = line.lower()
        hits = sum(1 for k in skills if re.search(rf"(?<![\w+#]){re.escape(k)}(?![\w+#])", low))
        return (
            3 * bool(_METRIC.search(line))
            + 2 * min(hits, 2)
            + bool(re.search(r["lead_verbs"], low))
            + bool(re.search(r["design_verbs"], low))
            - i * 0.01
        )

    lines = resume_lines(resume_text)
    ranked = sorted(enumerate(lines), key=lambda il: -score(*il))
    out: list[MockQuestion] = []
    for _, line in ranked[:n]:
        low = line.lower()
        shown = line if len(line) <= 220 else line[:217] + "…"
        metric = _METRIC.search(line)
        # no number: the line's first verb says whether it's a design or a leadership story
        verbs = [
            (m.start(), k) for k in ("design", "lead") if (m := re.search(r[f"{k}_verbs"], low))
        ]
        kind = "metric" if metric else min(verbs)[1] if verbs else "story"
        t = r["ask"][kind]
        out.append(
            MockQuestion(
                question=t["ask"].format(
                    line=shown, metric=metric.group(0).strip() if metric else ""
                ),
                category=t["category"],
                proves="your own part in what your resume claims",
                resume_line=shown,
            )
        )
    return out


def pick_questions(
    job: Job,
    role: dict[str, Any] | None,
    skill_gaps: list[str] | None = None,
    resume_text: str = "",
    focus: str = "mixed",
) -> list[MockQuestion]:
    """Gaps first (at most `max_gaps`: the role's own, then skills the job lists that your
    resume doesn't show), then a deep dive into one of your resume lines, then what your
    resume shows, then fallbacks. `focus="resume"`: resume deep dives first, filled up with
    the rest."""
    r = rules()
    by_signal, n = r["by_signal"], int(r["questions"])
    if focus == "resume":
        deep = resume_questions(job, resume_text, n)
        if len(deep) < n:
            deep += [q for q in pick_questions(job, role, skill_gaps) if not q.gap]
        return deep[:n]
    demands = [d for d in (role or {}).get("demands", []) if d.get("signal") in by_signal]
    out: list[MockQuestion] = []
    seen: set[str] = set()

    def add(d: dict[str, Any], gap: bool) -> None:
        sig = d["signal"]
        if sig in seen or len(out) >= n:
            return
        seen.add(sig)
        q = by_signal[sig]
        out.append(
            MockQuestion(
                question=q["ask"],
                category=q["category"],
                proves=d.get("label") or sig.replace("_", " "),
                gap=gap,
                jd_line=d.get("jd_line"),
            )
        )

    for d in [d for d in demands if not d.get("resume_line")][: int(r["max_gaps"])]:
        add(d, gap=True)
    out += _skill_gap_questions(job, skill_gaps or [], int(r["max_gaps"]) - len(out))
    out += resume_questions(job, resume_text, int(r["resume"]["in_mix"]))
    for d in [d for d in demands if d.get("resume_line")]:
        add(d, gap=False)
    mgmt = float((role or {}).get("jd_mgmt", 0))
    fallback = r["fallback"]["leadership" if mgmt >= float(r["mgmt_share"]) else "ic"]
    for f in fallback:
        if len(out) >= n:
            break
        ask = f["ask"].format(company=job.company)
        if all(q.question != ask for q in out):
            out.append(
                MockQuestion(question=ask, category=f["category"], proves="fit for the role")
            )
    return out[:n]


def new_session(
    application_id: str,
    job: Job,
    role: dict[str, Any] | None,
    skill_gaps: list[str] | None = None,
    resume_text: str = "",
    focus: str = "mixed",
) -> MockSession:
    return MockSession(
        id=uuid.uuid4().hex[:12],
        application_id=application_id,
        created_at=utcnow(),
        questions=pick_questions(job, role, skill_gaps, resume_text, focus),
        focus=focus,
    )


SYSTEM = """You are a fair, specific interview coach. Grade the candidate's typed answer
against the rubric. Be concrete and brief. The stronger answer must use ONLY facts from the
candidate's resume and their own answer: never invent numbers, employers, systems, people
or outcomes. Where a detail is missing, write [add: what kind of detail] instead."""

PROMPT = """<job>{title} at {company} (level: {level})
{description}</job>

<resume>{resume}</resume>

<question proves="{proves}">{question}</question>
<answer>{answer}</answer>

<rubric>
{rubric}
</rubric>

Score the answer 1-5 overall (3 = acceptable for this level). List up to 3 things that
worked and up to 3 that are missing, then write a stronger answer of at most 180 words."""

SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["score", "worked", "missing", "stronger"],
    "properties": {
        "score": {"type": "integer"},
        "worked": {"type": "array", "items": {"type": "string"}},
        "missing": {"type": "array", "items": {"type": "string"}},
        "stronger": {"type": "string"},
    },
}


def grade_answer(
    llm: LLMProvider,
    job: Job,
    q: MockQuestion,
    answer: str,
    resume_text: str,
    check: ClaimCheck | None = None,
    skills: list[str] | None = None,
) -> Grade:
    rubric = rubric_text()
    reply = json.loads(
        llm.complete(
            [
                LLMMessage(
                    role="user",
                    content=PROMPT.format(
                        title=job.title,
                        company=job.company,
                        level=job.level.value,
                        description=job.description[:4000],
                        resume=resume_text[:8000] or "(not provided)",
                        proves=q.proves,
                        question=q.question,
                        answer=answer[:4000],
                        rubric=rubric,
                    ),
                )
            ],
            system=SYSTEM,
            max_tokens=3000,
            json_schema=SCHEMA,
        )
    )
    return make_grade(
        answer,
        reply.get("score", 1),
        reply.get("worked", []),
        reply.get("missing", []),
        reply.get("stronger"),
        resume_text,
        check,
        skills,
    )


def rubric_text() -> str:
    return "\n".join(f"- {k}: {v}" for k, v in rules()["rubric"].items())


def make_grade(
    answer: str,
    score: object,
    worked: list[Any],
    missing: list[Any],
    stronger: str | None,
    resume_text: str,
    check: ClaimCheck | None = None,
    skills: list[str] | None = None,
    by: str | None = None,
    follow_ups: list[FollowUp] | None = None,
) -> Grade:
    """A grader's verdict as a Grade: score clamped to 1-5, at most 3 points each, and the
    stronger answer dropped (with a note) if it claims facts from neither your resume nor
    your answers (to the question and its follow-ups)."""
    follow_ups = [f for f in follow_ups or [] if f.question.strip() and f.answer.strip()][
        : int(rules()["follow_ups"]["max"])
    ]
    said = "\n".join([answer, *(f.answer for f in follow_ups)])
    better: str | None = str(stronger or "").strip() or None
    note = None
    if better and check:
        # strip the [add: ...] prompts: they ask you for details, they don't claim any
        claims = check(
            re.sub(r"\[add:[^\]]*\]", "", better), f"{resume_text}\n{said}", skills or []
        )
        if claims:
            better = None
            note = (
                "The suggested rewrite added details that aren't in your resume or your answer "
                f"({', '.join(claims[:5])}), so it was left out. Use the missing points instead."
            )
    try:
        n = int(score)  # type: ignore[call-overload]
    except (TypeError, ValueError):
        n = 1
    return Grade(
        answer=answer,
        score=max(1, min(5, n)),
        worked=[str(x) for x in worked if str(x).strip()][:3],
        missing=[str(x) for x in missing if str(x).strip()][:3],
        stronger=better,
        note=note,
        at=utcnow(),
        by=by,
        follow_ups=follow_ups,
    )


def weak_categories(sessions: list[MockSession]) -> list[Category]:
    """Categories of weak answers (score <= weak_score), most frequent first."""
    weak = int(rules()["weak_score"])
    count: dict[Category, int] = {}
    for s in sessions:
        for i, g in s.grades.items():
            if g.score <= weak and i < len(s.questions):
                c = s.questions[i].category
                count[c] = count.get(c, 0) + 1
    return sorted(count, key=lambda c: -count[c])
