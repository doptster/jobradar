"""Assisted apply: everything you need to submit, nothing submitted for you (ADR 0002).

- Cover letter: LLM-written, grounded in the resume text and the JD only.
- Answers: deterministic where possible (salary expectation, location, notice period
  from config) and LLM-drafted for open questions ("why this role?"), each marked
  `needs_review`.
- Checklist: concrete steps, including the posting URL to open.
"""

from __future__ import annotations

import json
from typing import Any

from jobradar_core.config import AppConfig
from jobradar_core.contracts import LLMMessage, LLMProvider
from jobradar_core.models import Job
from pydantic import BaseModel


class Answer(BaseModel):
    question: str
    answer: str
    source: str  # "config" | "estimate" | "llm"
    needs_review: bool = True


class ApplyPack(BaseModel):
    job_fingerprint: str
    apply_url: str
    cover_letter: str
    answers: list[Answer]
    checklist: list[str]
    impl: str = "apply-assist@0.1.0"


SYSTEM = """You write concise, specific job application material for a candidate who will
edit and send it themselves. Use ONLY facts from the resume and the job description. Never
invent achievements, numbers, employers or technologies. Plain, confident, no clichés
("I am writing to express", "passionate", "synergy"). No placeholders like [Company]."""

LETTER_PROMPT = """<job>
{title} at {company}
{description}
</job>

<resume>
{resume}
</resume>

Write a cover letter of at most 220 words: a one-line opener naming the role, two short
paragraphs linking 2-3 concrete resume achievements to the job's needs, and a one-line
close. Sign off with the candidate's name if the resume has it."""

ANSWERS_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["why_role", "why_company", "relevant_project"],
    "properties": {
        "why_role": {"type": "string"},
        "why_company": {"type": "string"},
        "relevant_project": {"type": "string"},
    },
}

ANSWERS_PROMPT = """<job>
{title} at {company}
{description}
</job>

<resume>
{resume}
</resume>

Draft 2-4 sentence answers, in the first person, to common application questions:
why_role ("Why are you interested in this role?"), why_company ("Why do you want to work
here?" — only use what the JD says about the company), relevant_project ("Describe a
relevant project" — pick the single most relevant resume achievement)."""


def salary_answer(cfg: AppConfig, job: Job) -> Answer | None:
    sp = cfg.search.salary
    est = job.effective_salary(include_estimated=True)
    anchor = sp.floor(job.country.value)
    if est and est.max:
        # aim at the upper half of the band when it clears your floor
        anchor = max(anchor or 0, round(((est.p50 or est.min or est.max) + est.max) / 2, -3))
    if not anchor:
        return None
    src = "estimate" if est and est.source == "estimated" else ("config" if not est else "listed")
    return Answer(
        question="Expected monthly salary",
        answer=f"{sp.currency} {anchor:,.0f} per month, open to discussing the full package.",
        source=src,
    )


class ApplyAssistant:
    def __init__(self, cfg: AppConfig, llm: LLMProvider | None) -> None:
        self.cfg, self.llm = cfg, llm

    def build(self, job: Job, resume_text: str, extra: dict[str, str] | None = None) -> ApplyPack:
        """`extra`: optional config-backed facts, e.g. {"Notice period": "1 month"}."""
        answers: list[Answer] = []
        if sal := salary_answer(self.cfg, job):
            answers.append(sal)
        for q, a in (extra or {}).items():
            answers.append(Answer(question=q, answer=a, source="config", needs_review=False))
        letter = ""
        if self.llm is not None:
            ctx = {
                "title": job.title,
                "company": job.company,
                "description": job.description[:8000],
                "resume": resume_text[:12000],
            }
            letter = self.llm.complete(
                [LLMMessage(role="user", content=LETTER_PROMPT.format(**ctx))],
                system=SYSTEM,
                max_tokens=4000,
            ).strip()
            drafted = json.loads(
                self.llm.complete(
                    [LLMMessage(role="user", content=ANSWERS_PROMPT.format(**ctx))],
                    system=SYSTEM,
                    max_tokens=4000,
                    json_schema=ANSWERS_SCHEMA,
                )
            )
            labels = {
                "why_role": "Why are you interested in this role?",
                "why_company": f"Why do you want to work at {job.company}?",
                "relevant_project": "Describe a relevant project.",
            }
            answers += [
                Answer(question=labels[k], answer=v, source="llm") for k, v in drafted.items() if v
            ]
        checklist = [
            "Review the tailored resume and accept only edits that are true.",
            "Read the cover letter aloud once; add one personal line about the company.",
            "Check every answer marked 'review' before pasting.",
            f"Open the posting and apply: {job.url}",
            "Move the card to 'Applied' in the tracker once submitted.",
        ]
        return ApplyPack(
            job_fingerprint=job.fingerprint,
            apply_url=job.url,
            cover_letter=letter,
            answers=answers,
            checklist=checklist,
        )
