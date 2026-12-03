import json

from jobradar_apply_assist import (
    KINDS,
    OutreachWriter,
    Proof,
    kinds,
    proofs_from_role,
    template_draft,
)
from jobradar_core.models import Job
from jobradar_llm.fake import FakeProvider
from jobradar_resume.tailor import find_new_claims

JOB = Job.model_validate(
    {
        "title": "Head of Engineering",
        "company": "InsureCo",
        "url": "https://jobs.example/1",
        "description": "Lead and grow a team of 8 engineers. Kubernetes and Go.",
    }
)
RESUME = "Jane Tan\nLead Engineer, PayCo 2019-2024\n- Led a team of 6 engineers building payments\n"
PROOFS = [
    Proof(demand="Leading a team", resume_line="- Led a team of 6 engineers building payments")
]


def test_every_kind_has_a_template() -> None:
    assert [k.kind for k in kinds()] == list(KINDS)
    for k in KINDS:
        d = template_draft(k, JOB, PROOFS, "Jane Tan", "Ahmad Razak")
        assert d.source == "template" and d.body.startswith("Hi Ahmad,")
        assert "Head of Engineering" in d.subject + d.body
        assert "led a team of 6 engineers" in d.body  # your own line, lower-cased mid-sentence
        assert d.body.rstrip().endswith("Jane Tan") and "{" not in d.body


def test_template_without_proof_or_names_stays_plain() -> None:
    d = template_draft("recruiter_reply", JOB, [], None)
    assert d.body.startswith("Hi,") and "[your name]" in d.body
    assert "client's name" in d.body and "salary budget" in d.body


def test_proofs_come_from_the_role_match() -> None:
    role = {
        "demands": [
            {"label": "Leading a team", "jd_line": "Lead a team", "resume_line": "Led 6"},
            {"label": "Hiring", "jd_line": "Grow the team", "resume_line": None},
            {"label": "Mentoring", "jd_line": "Mentor", "resume_line": "Led 6"},
        ]
    }
    assert [p.demand for p in proofs_from_role(role)] == ["Leading a team"]
    assert proofs_from_role(None) == []


def test_llm_draft_flags_facts_not_in_the_resume() -> None:
    reply = {
        "subject": "Head of Engineering at InsureCo",
        "body": "Hi Ahmad, I led a team of 6 engineers and cut costs by 40% using Kubernetes.",
    }
    llm = FakeProvider(responses={"Write a": json.dumps(reply)})
    d = OutreachWriter(llm, find_new_claims).draft(
        "hiring_manager", JOB, RESUME, PROOFS, "Jane Tan", "Ahmad Razak", ["kubernetes", "go"]
    )
    assert d.source == "llm" and d.body == reply["body"]
    assert "40%" in d.warnings and "kubernetes" in [w.lower() for w in d.warnings]
    assert "Ahmad" not in d.warnings and "InsureCo" not in d.warnings  # allowed facts
    prompt = llm.calls[0]["messages"][0].content
    assert "Led a team of 6" in prompt and "note to the hiring manager" in prompt


def test_empty_llm_reply_falls_back_to_the_template() -> None:
    llm = FakeProvider(responses={"Write a": json.dumps({"subject": "x", "body": ""})})
    d = OutreachWriter(llm).draft("follow_up", JOB, RESUME, PROOFS, "Jane Tan")
    assert d.source == "template"
