"""On-demand LLM comparison of a resume and one job description (needs an LLM key).

Grounded: every 'evidence' must be copied from the resume; the model is told to answer
'missing' rather than infer. Runs only when the user asks for it.
"""

from __future__ import annotations

import json
from typing import Any, Literal

from jobradar_core.contracts import LLMMessage, LLMProvider
from pydantic import BaseModel


class Requirement(BaseModel):
    requirement: str
    verdict: Literal["strong", "partial", "missing"]
    evidence: str  # quoted from the resume, or "" when missing
    advice: str


class DeepCompare(BaseModel):
    summary: str
    overall: Literal["strong", "good", "stretch", "weak"]
    requirements: list[Requirement]


SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["summary", "overall", "requirements"],
    "properties": {
        "summary": {"type": "string"},
        "overall": {"type": "string", "enum": ["strong", "good", "stretch", "weak"]},
        "requirements": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["requirement", "verdict", "evidence", "advice"],
                "properties": {
                    "requirement": {"type": "string"},
                    "verdict": {"type": "string", "enum": ["strong", "partial", "missing"]},
                    "evidence": {"type": "string"},
                    "advice": {"type": "string"},
                },
            },
        },
    },
}

PROMPT = """Compare this candidate's resume with the job description.

<job>
{jd}
</job>

<resume>
{resume}
</resume>

List the 6-10 most important requirements of the job (responsibilities, seniority, scope,
domain, key technologies). For each, give a verdict:
- strong: the resume clearly shows it; quote the resume line as evidence
- partial: related but weaker or indirect evidence; quote it
- missing: the resume doesn't show it; evidence must be ""
Never infer experience the resume doesn't state. Advice: one line on how to close the
gap or present the evidence better (honestly). Then a 2-3 sentence summary on the nature
of the role vs the candidate (hands-on vs people management, scope, domain) and an
overall rating."""


def deep_compare(llm: LLMProvider, resume_text: str, jd: str) -> DeepCompare:
    reply = llm.complete(
        [LLMMessage(role="user", content=PROMPT.format(jd=jd[:10000], resume=resume_text[:10000]))],
        json_schema=SCHEMA,
        max_tokens=6000,
    )
    return DeepCompare.model_validate(json.loads(reply))
