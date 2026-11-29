from __future__ import annotations

from pydantic import BaseModel, Field


class Role(BaseModel):
    title: str
    company: str
    start: str = ""
    end: str = ""
    bullets: list[str] = Field(default_factory=list)


class Resume(BaseModel):
    """Structured resume. Every field is derived from the uploaded document."""

    name: str = ""
    headline: str = ""
    contact: list[str] = Field(default_factory=list)
    summary: str = ""
    skills: list[str] = Field(default_factory=list)
    experience: list[Role] = Field(default_factory=list)
    education: list[str] = Field(default_factory=list)
    other: dict[str, list[str]] = Field(default_factory=dict)  # section title -> lines
    text: str = ""  # full extracted text, used for grounding checks


class Suggestion(BaseModel):
    section: str  # "summary" | "skills" | "experience[0].bullets[2]" | ...
    original: str
    suggested: str
    reason: str
    new_claims: list[str] = Field(default_factory=list)  # facts not found in the resume


class TailorResult(BaseModel):
    job_fingerprint: str
    suggestions: list[Suggestion]
    keywords_present: list[str]
    keywords_missing: list[str]
    coverage: float  # share of the JD's skills already in the resume
    impl: str
