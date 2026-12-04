"""LLM-generated practice Q&A and a company dossier.

Generated questions are labelled `generated` (they are likely questions, not leaked
real ones). The dossier uses Claude's web search when available and keeps only links
that came back in the search results; otherwise it says it's based on the JD alone.
"""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urlsplit

from jobradar_core.contracts import LLMMessage, LLMProvider
from jobradar_core.models import Job
from pydantic import BaseModel, Field

from .bank import Band


class QA(BaseModel):
    category: str
    question: str
    why_asked: str
    model_answer: str  # an outline grounded in the candidate's resume where possible
    source: str = "generated"


QA_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["items"],
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["category", "question", "why_asked", "model_answer"],
                "properties": {
                    "category": {
                        "type": "string",
                        "enum": ["dsa", "system_design", "behavioural", "leadership"],
                    },
                    "question": {"type": "string"},
                    "why_asked": {"type": "string"},
                    "model_answer": {"type": "string"},
                },
            },
        }
    },
}

QA_PROMPT = """You are preparing a candidate for an interview.

<job>{title} at {company}
{description}</job>
<level_band>{band}</level_band>
<candidate_resume>{resume}</candidate_resume>

Write {n} likely interview questions for this role, mixed across categories in
proportion to the level band (staff/manager roles: more system design and leadership).
For each: why the interviewer asks it, and a model answer outline (5-8 bullet lines)
that uses the candidate's real experience from the resume where relevant. Never invent
facts about the candidate; where the resume has no example, say what kind of example
to prepare."""


def generate_questions(
    llm: LLMProvider, job: Job, band: Band, resume_text: str = "", n: int = 8
) -> list[QA]:
    reply = llm.complete(
        [
            LLMMessage(
                role="user",
                content=QA_PROMPT.format(
                    title=job.title,
                    company=job.company,
                    description=job.description[:6000],
                    band=band,
                    resume=resume_text[:6000] or "(not provided)",
                    n=n,
                ),
            )
        ],
        json_schema=QA_SCHEMA,
        max_tokens=12000,
    )
    return [QA.model_validate(i) for i in json.loads(reply).get("items", [])][:n]


class Source(BaseModel):
    title: str
    url: str


class Dossier(BaseModel):
    company: str
    summary: str
    talking_points: list[str] = Field(default_factory=list)
    sources: list[Source] = Field(default_factory=list)
    grounded: bool  # True when built from web search results


DOSSIER_PROMPT = """Research {company} for a candidate interviewing for "{title}".
Search for: what the company does and its business model, recent news (last 12
months), engineering blog or tech stack, and culture or values. Then reply with only
JSON: {{"summary": str (120-200 words), "talking_points": [str x 4-6 specific things
the candidate could mention or ask about], "sources": [{{"title": str, "url": str}}]}}
Only cite URLs that appeared in your search results."""


def _norm(u: str) -> str:
    p = urlsplit(u.strip())
    return f"{p.netloc.lower().removeprefix('www.')}{p.path.rstrip('/')}"


def search_json(
    client: Any, model: str, prompt: str, max_uses: int = 5
) -> tuple[dict[str, Any], set[str]]:
    """Ask Claude with the web search tool for a JSON reply.

    Returns the parsed JSON and the normalised URLs that really came back from the searches,
    so callers keep only cited links that were seen.
    """
    tool = {"type": "web_search_20260209", "name": "web_search", "max_uses": max_uses}
    messages: list[dict[str, Any]] = [{"role": "user", "content": prompt}]
    seen: set[str] = set()
    text = ""
    for _ in range(3):
        resp = client.messages.create(model=model, max_tokens=8000, messages=messages, tools=[tool])
        for b in resp.content:
            if b.type == "web_search_tool_result" and isinstance(b.content, list):
                seen |= {_norm(r.url) for r in b.content if getattr(r, "url", None)}
            elif b.type == "text":
                text += b.text
        if resp.stop_reason != "pause_turn":
            break
        messages.append({"role": "assistant", "content": resp.content})
    m = re.search(r"\{.*\}", text, re.S)
    try:
        data = json.loads(m.group(0)) if m else {}
    except json.JSONDecodeError:
        data = {}
    return (data if isinstance(data, dict) else {}), seen


def grounded_sources(data: dict[str, Any], seen: set[str]) -> list[Source]:
    return [
        Source(title=str(s.get("title") or s["url"]), url=s["url"])
        for s in data.get("sources", [])
        if isinstance(s, dict) and s.get("url") and _norm(s["url"]) in seen
    ]


def build_dossier(
    job: Job, client: Any = None, llm: LLMProvider | None = None, model: str = "claude-opus-5-5"
) -> Dossier:
    """`client`: an anthropic.Anthropic (web search). Falls back to `llm` on the JD only."""
    if client is not None:
        prompt = DOSSIER_PROMPT.format(company=job.company, title=job.title)
        data, seen = search_json(client, model, prompt, 5)
        sources = grounded_sources(data, seen)
        return Dossier(
            company=job.company,
            summary=data.get("summary", ""),
            talking_points=data.get("talking_points", []),
            sources=sources,
            grounded=True,
        )
    if llm is None:
        raise ValueError("needs an LLM")
    schema = {
        "type": "object",
        "additionalProperties": False,
        "required": ["summary", "talking_points"],
        "properties": {
            "summary": {"type": "string"},
            "talking_points": {"type": "array", "items": {"type": "string"}},
        },
    }
    reply = llm.complete(
        [
            LLMMessage(
                role="user",
                content=(
                    "From this job description only (no outside facts), summarise what "
                    f"{job.company} does and what this team needs, and list 4-6 talking "
                    f"points or questions for the candidate.\n\n{job.description[:8000]}"
                ),
            )
        ],
        json_schema=schema,
        max_tokens=3000,
    )
    data = json.loads(reply)
    return Dossier(
        company=job.company,
        summary=data["summary"],
        talking_points=data["talking_points"],
        grounded=False,
    )
