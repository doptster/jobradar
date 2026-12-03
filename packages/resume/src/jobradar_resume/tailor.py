"""Per-job resume tailoring, grounded in the candidate's own resume.

The LLM may only reorder, rephrase and emphasise what the resume already says.
`find_new_claims` then checks every suggestion: numbers, skills and capitalised terms
that don't appear anywhere in the original resume are flagged so the UI can warn
before the candidate accepts them. Nothing is ever applied automatically.
"""

from __future__ import annotations

import json
import re
from typing import Any

from jobradar_core.contracts import LLMMessage, LLMProvider
from jobradar_core.models import Job

from .models import Resume, Suggestion, TailorResult

_NUM = re.compile(r"\d[\d,.]*\s*(?:%|x|k|m|\+)?", re.I)
_CAP = re.compile(r"\b[A-Z][A-Za-z0-9+#.]{1,}(?:\s+[A-Z][A-Za-z0-9+#.]+)*\b")
_STOP = {
    "I",
    "The",
    "A",
    "An",
    "Led",
    "Built",
    "Designed",
    "Drove",
    "Owned",
    "Managed",
    "Delivered",
    "Improved",
    "Reduced",
    "Increased",
    "Created",
    "Developed",
    "Mentored",
    "Partnered",
    "Launched",
    "Scaled",
    "Implemented",
    "Architected",
    "Spearheaded",
    # sentence starters in messages and answers ("At PayCo I...", "In 2021 we...")
    "At",
    "In",
    "On",
    "For",
    "With",
    "When",
    "As",
    "My",
    "We",
    "Our",
    "Hi",
    "Thanks",
    "Thank",
    "Could",
    "Would",
    "Can",
    "Please",
    "Happy",
    "Best",
    "Regards",
    "Dear",
    "Hello",
    "Looking",
    "If",
    "It",
    "This",
    "That",
    "Is",
    "Are",
    "Do",
    "What",
    "How",
    "Why",
}


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.lower())


def find_new_claims(suggested: str, resume_text: str, skills: list[str]) -> list[str]:
    """Facts in `suggested` that the resume never mentions."""
    base = _norm(resume_text)
    claims: list[str] = []
    for m in _NUM.findall(suggested):
        digits = re.sub(r"[^\d]", "", m)
        if digits and digits not in re.sub(r"[^\d]", " ", base).split():
            claims.append(m.strip())
    for m in _CAP.findall(suggested):
        words = [w for w in m.split() if w not in _STOP]
        term = " ".join(words)
        if term and _norm(term) not in base:
            claims.append(term)
    for s in skills:
        if (
            re.search(rf"(?<![\w+#]){re.escape(s)}(?![\w+#])", suggested, re.I)
            and _norm(s) not in base
        ):
            claims.append(s)
    return list(dict.fromkeys(claims))


def keyword_coverage(resume: Resume, job: Job) -> tuple[list[str], list[str], float]:
    text = _norm(resume.text + " " + " ".join(resume.skills))
    present = [s for s in job.skills if _norm(s) in text]
    missing = [s for s in job.skills if s not in present]
    cov = len(present) / len(job.skills) if job.skills else 1.0
    return present, missing, round(cov, 3)


SUGGESTION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["suggestions"],
    "properties": {
        "suggestions": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["section", "original", "suggested", "reason"],
                "properties": {
                    "section": {"type": "string"},
                    "original": {"type": "string"},
                    "suggested": {"type": "string"},
                    "reason": {"type": "string"},
                },
            },
        }
    },
}

SYSTEM = """You tailor resumes to job descriptions for a candidate who will review every
edit. Hard rules:
- Use ONLY facts stated in the resume. Never invent employers, titles, dates, numbers,
  technologies, certifications or outcomes.
- You may reorder emphasis, tighten wording, mirror the job's terminology for things the
  candidate demonstrably did, and move the most relevant points first.
- If a job requirement is not supported by the resume, do not add it; mention it in a
  reason instead so the candidate can decide.
- Keep each bullet to one or two lines. Return at most 8 suggestions, most impactful
  first. "original" must be copied exactly from the resume."""

PROMPT = """<job>
Title: {title}
Company: {company}
Skills mentioned: {skills}
{description}
</job>

<resume>
{resume}
</resume>

Suggest edits to the summary, skills ordering and experience bullets that make this
resume a stronger, truthful match for the job. For "section" use "summary", "skills" or
"experience[i].bullets[j]" (0-based)."""


def _resume_view(r: Resume) -> str:
    out = [f"SUMMARY: {r.summary}", f"SKILLS: {', '.join(r.skills)}"]
    for i, role in enumerate(r.experience):
        out.append(f"experience[{i}]: {role.title} — {role.company} ({role.start}–{role.end})")
        out += [f"  bullets[{j}]: {b}" for j, b in enumerate(role.bullets)]
    if not r.experience:
        out.append(r.text[:6000])
    return "\n".join(out)


class LLMTailor:
    name = "llm-grounded"
    version = "0.1.0"

    def __init__(self, llm: LLMProvider, known_skills: list[str] | None = None) -> None:
        self.llm = llm
        self.known_skills = known_skills or []

    def tailor(self, resume: Resume, job: Job, fingerprint: str) -> TailorResult:
        prompt = PROMPT.format(
            title=job.title,
            company=job.company,
            skills=", ".join(job.skills) or "n/a",
            description=job.description[:8000],
            resume=_resume_view(resume),
        )
        reply = self.llm.complete(
            [LLMMessage(role="user", content=prompt)],
            system=SYSTEM,
            json_schema=SUGGESTION_SCHEMA,
            max_tokens=8000,
        )
        raw = json.loads(reply).get("suggestions", [])
        sugg = [
            Suggestion(
                **s,
                new_claims=find_new_claims(
                    s["suggested"],
                    resume.text + " " + s["original"],
                    self.known_skills + job.skills,
                ),
            )
            for s in raw
            if s.get("suggested") and s.get("suggested") != s.get("original")
        ]
        present, missing, cov = keyword_coverage(resume, job)
        return TailorResult(
            job_fingerprint=fingerprint,
            suggestions=sugg,
            keywords_present=present,
            keywords_missing=missing,
            coverage=cov,
            impl=f"{self.name}@{self.version}",
        )


def apply_suggestions(resume: Resume, accepted: list[Suggestion]) -> Resume:
    """Return a copy of `resume` with the accepted suggestions applied."""
    r = resume.model_copy(deep=True)
    for s in accepted:
        if s.section == "summary":
            r.summary = s.suggested
        elif s.section == "skills":
            r.skills = [x.strip() for x in re.split(r"[,;|]", s.suggested) if x.strip()]
        elif m := re.fullmatch(r"experience\[(\d+)\]\.bullets\[(\d+)\]", s.section):
            i, j = int(m.group(1)), int(m.group(2))
            if i < len(r.experience) and j < len(r.experience[i].bullets):
                r.experience[i].bullets[j] = s.suggested
    return r
