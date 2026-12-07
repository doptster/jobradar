"""Outreach drafts: a referral ask, a note to the hiring manager, a reply to a recruiter,
a follow-up after applying, a thank-you after an interview.

Never sent for you. With an LLM the draft is written from your resume and what the job asks
for, then checked for facts your resume doesn't contain (flagged, not silently kept).
Without one, a short template (outreach.yaml) is filled from your best-matching resume line.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from functools import cache
from pathlib import Path
from typing import Any, Literal

import yaml
from jobradar_core.contracts import LLMMessage, LLMProvider
from jobradar_core.models import Job
from pydantic import BaseModel

Kind = Literal["referral", "hiring_manager", "recruiter_reply", "follow_up", "thank_you"]
KINDS: tuple[Kind, ...] = (
    "referral",
    "hiring_manager",
    "recruiter_reply",
    "follow_up",
    "thank_you",
)
VERSION = "0.1.0"
# (suggested text, facts it may use, skills) -> claims not found in those facts
ClaimCheck = Callable[[str, str, list[str]], list[str]]


class Proof(BaseModel):
    """A resume line that shows something the job asks for."""

    demand: str  # e.g. "Leading a team"
    resume_line: str


class OutreachDraft(BaseModel):
    kind: Kind
    label: str
    subject: str
    body: str
    source: Literal["llm", "template"]
    warnings: list[str] = []  # facts in the draft that your resume doesn't show
    impl: str = f"outreach@{VERSION}"


class KindInfo(BaseModel):
    kind: Kind
    label: str
    when: str


@cache
def rules() -> dict[str, Any]:
    return dict(
        yaml.safe_load((Path(__file__).parent / "outreach.yaml").read_text(encoding="utf-8"))
    )


def kinds() -> list[KindInfo]:
    k = rules()["kinds"]
    return [KindInfo(kind=x, label=k[x]["label"], when=k[x]["when"]) for x in KINDS]


def _first_name(name: str | None) -> str:
    return (name or "").strip().split(" ")[0] if name and name.strip() else ""


def _clean(line: str) -> str:
    line = line.strip().lstrip("-•* ").rstrip(".")
    return line[:1].lower() + line[1:] if line[:2].istitle() and not line[:2].isupper() else line


def template_draft(
    kind: Kind, job: Job, proofs: list[Proof], name: str | None, contact: str | None = None
) -> OutreachDraft:
    r = rules()
    k = r["kinds"][kind]
    lines = [_clean(p.resume_line) for p in proofs if p.resume_line.strip()]
    proof = (
        (f"{lines[0]}" + (f"; and {lines[1]}." if len(lines) > 1 else "."))
        if lines
        else r["generic_proof"]
    )
    proof_short = f"{lines[0]}." if lines else r["generic_proof"]
    contact_first = _first_name(contact)
    vals = {
        "title": job.title,
        "company": job.company,
        "greeting": f"Hi {contact_first}," if contact_first else "Hi,",
        "name": name or "",
        "sign": name or "[your name]",
        "proof": proof,
        "proof_short": proof_short,
    }
    return OutreachDraft(
        kind=kind,
        label=k["label"],
        subject=k["subject"].format(**vals),
        body=k["body"].format(**vals).strip(),
        source="template",
    )


SYSTEM = """You draft short professional messages that a job seeker will edit and send
themselves. Use ONLY facts from the resume and the job. Never invent achievements, numbers,
employers, people or technologies. Plain and specific, at most 120 words in the body, no
clichés ("I hope this finds you well", "passionate", "synergy"), no placeholders except
[name] when the recipient's name is unknown."""

PROMPT = """<job>
{title} at {company}
{description}
</job>

<resume>
{resume}
</resume>

<best_matches>
{proofs}
</best_matches>

Write a {label_lower} ({when_lower}). Recipient: {contact}. Sign off as {sign}.
Use one or two of the best matches as evidence. Return a subject line and the body."""

SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["subject", "body"],
    "properties": {"subject": {"type": "string"}, "body": {"type": "string"}},
}


class OutreachWriter:
    def __init__(self, llm: LLMProvider | None, check: ClaimCheck | None = None) -> None:
        self.llm, self.check = llm, check

    def draft(
        self,
        kind: Kind,
        job: Job,
        resume_text: str,
        proofs: list[Proof],
        name: str | None,
        contact: str | None = None,
        skills: list[str] | None = None,
    ) -> OutreachDraft:
        if self.llm is None:
            return template_draft(kind, job, proofs, name, contact)
        k = rules()["kinds"][kind]
        ctx = {
            "title": job.title,
            "company": job.company,
            "description": job.description[:6000],
            "resume": resume_text[:10000],
            "proofs": "\n".join(f"- {p.demand}: {p.resume_line}" for p in proofs[:4]) or "-",
            "label_lower": k["label"].lower(),
            "when_lower": k["when"].lower(),
            "contact": contact or "unknown (greet without a name)",
            "sign": name or "the candidate",
        }
        out = json.loads(
            self.llm.complete(
                [LLMMessage(role="user", content=PROMPT.format(**ctx))],
                system=SYSTEM,
                max_tokens=1500,
                json_schema=SCHEMA,
            )
        )
        subject, body = str(out.get("subject", "")).strip(), str(out.get("body", "")).strip()
        if not body:
            return template_draft(kind, job, proofs, name, contact)
        warnings: list[str] = []
        if self.check:
            # what the draft may mention: your resume, the role, the company, the recipient
            facts = "\n".join([resume_text, job.title, job.company, contact or "", name or ""])
            warnings = self.check(f"{subject}\n{body}", facts, skills or [])
        return OutreachDraft(
            kind=kind, label=k["label"], subject=subject, body=body, source="llm", warnings=warnings
        )


def proofs_from_role(role: dict[str, Any] | None, limit: int = 3) -> list[Proof]:
    """Your resume lines that match the job's demands (from the stored role match)."""
    out: list[Proof] = []
    for d in (role or {}).get("demands", []):
        line = d.get("resume_line")
        if line and all(p.resume_line != line for p in out):
            out.append(Proof(demand=d.get("label", ""), resume_line=line))
    return out[:limit]
