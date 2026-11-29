"""PDF -> Resume. Heuristic parser (no LLM) plus optional LLM structuring."""

from __future__ import annotations

import io
import json
import re
from typing import Any

import pdfplumber
from jobradar_core.contracts import LLMMessage, LLMProvider

from .models import Resume, Role

SECTION_ALIASES = {
    "summary": ["summary", "profile", "about", "about me", "professional summary", "objective"],
    "experience": [
        "experience",
        "work experience",
        "professional experience",
        "employment",
        "employment history",
        "career history",
        "work history",
    ],
    "skills": [
        "skills",
        "technical skills",
        "core skills",
        "technologies",
        "tech stack",
        "core competencies",
        "competencies",
    ],
    "education": ["education", "qualifications", "academic background"],
}
_HEADING = {alias: key for key, aliases in SECTION_ALIASES.items() for alias in aliases}
_BULLET = re.compile(r"^\s*([•●▪◦\-*–·]|\d+\.)\s+")
_DATES = re.compile(
    r"((?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{4}|\d{4})"
    r"\s*(?:-|–|—|to)\s*((?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)"
    r"[a-z]*\.?\s+\d{4}|\d{4}|present|current|now)",
    re.I,
)
_CID = re.compile(r"\(cid:\d+\)")  # unmapped glyphs, usually bullet symbols
_CONTACT = re.compile(r"@|\+?\d[\d\s-]{7,}|linkedin\.com|github\.com|https?://", re.I)


def pdf_text(data: bytes) -> str:
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        pages = [p.extract_text(x_tolerance=1.5) or "" for p in pdf.pages]
    return _CID.sub("•", "\n".join(pages)).strip()


def _heading(line: str) -> str | None:
    key = re.sub(r"[^a-z ]", "", line.lower()).strip()
    if len(line) <= 40 and key in _HEADING:
        return _HEADING[key]
    if line.isupper() and 3 <= len(line) <= 30 and len(line.split()) <= 4:
        return key or None  # unknown ALL-CAPS heading -> "other" section
    return None


def _split_skills(lines: list[str]) -> list[str]:
    items: list[str] = []
    for ln in lines:
        ln = re.sub(r"^[^:]{1,30}:\s*", "", _BULLET.sub("", ln))  # drop "Languages:" labels
        items += [s.strip(" .") for s in re.split(r"[,;|•/]", ln) if s.strip(" .")]
    return list(dict.fromkeys(items))


def _experience(lines: list[str]) -> list[Role]:
    roles: list[Role] = []
    for ln in lines:
        if _BULLET.match(ln) and roles:
            roles[-1].bullets.append(_BULLET.sub("", ln).strip())
            continue
        m = _DATES.search(ln)
        if m or not roles:
            head = _DATES.sub("", ln).strip(" ,|-–—")
            parts = [p.strip() for p in re.split(r"\s+(?:at|@|\||,|-|–|—)\s+", head, maxsplit=1)]
            title, company = [*parts, ""][:2]
            roles.append(
                Role(
                    title=title,
                    company=company,
                    start=m.group(1) if m else "",
                    end=m.group(2) if m else "",
                )
            )
        elif roles[-1].bullets:
            roles[-1].bullets[-1] += " " + ln.strip()  # wrapped bullet line
        elif not roles[-1].company:
            roles[-1].company = ln.strip()
        else:
            roles[-1].bullets.append(ln.strip())
    return [r for r in roles if r.title or r.bullets]


def parse_text(text: str) -> Resume:
    lines = [ln.rstrip() for ln in text.splitlines() if ln.strip()]
    sections: dict[str, list[str]] = {"_header": []}
    current = "_header"
    for ln in lines:
        h = _heading(ln.strip())
        if h:
            current = h
            sections.setdefault(current, [])
        else:
            sections[current].append(ln.strip())
    header = sections.pop("_header")
    contact = [ln for ln in header if _CONTACT.search(ln)]
    rest = [ln for ln in header if ln not in contact]
    known = {"summary", "experience", "skills", "education"}
    return Resume(
        name=rest[0] if rest else "",
        headline=rest[1] if len(rest) > 1 else "",
        contact=contact,
        summary=" ".join(sections.get("summary", [])),
        skills=_split_skills(sections.get("skills", [])),
        experience=_experience(sections.get("experience", [])),
        education=sections.get("education", []),
        other={k: v for k, v in sections.items() if k not in known},
        text=text,
    )


def parse_pdf(data: bytes) -> Resume:
    return parse_text(pdf_text(data))


RESUME_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["name", "headline", "contact", "summary", "skills", "experience", "education"],
    "properties": {
        "name": {"type": "string"},
        "headline": {"type": "string"},
        "contact": {"type": "array", "items": {"type": "string"}},
        "summary": {"type": "string"},
        "skills": {"type": "array", "items": {"type": "string"}},
        "experience": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["title", "company", "start", "end", "bullets"],
                "properties": {
                    "title": {"type": "string"},
                    "company": {"type": "string"},
                    "start": {"type": "string"},
                    "end": {"type": "string"},
                    "bullets": {"type": "array", "items": {"type": "string"}},
                },
            },
        },
        "education": {"type": "array", "items": {"type": "string"}},
    },
}

STRUCTURE_PROMPT = """Convert this resume text into the JSON schema. Copy wording verbatim:
do not rephrase, summarise, infer or add anything that is not in the text. Use "" or []
for anything missing.

<resume>
{text}
</resume>"""


def structure_with_llm(text: str, llm: LLMProvider) -> Resume:
    reply = llm.complete(
        [LLMMessage(role="user", content=STRUCTURE_PROMPT.format(text=text))],
        json_schema=RESUME_SCHEMA,
        max_tokens=16000,
    )
    data = json.loads(reply)
    return Resume.model_validate({**data, "text": text})
