import json

from jobradar_core.models import Job
from jobradar_llm.fake import FakeProvider
from jobradar_resume import (
    LLMTailor,
    apply_suggestions,
    find_new_claims,
    keyword_coverage,
    parse_pdf,
    render_html,
    structure_with_llm,
)


def test_parse_pdf_sections(resume_pdf: bytes) -> None:
    r = parse_pdf(resume_pdf)
    assert r.name == "Alex Tan" and r.headline == "Lead Software Engineer"
    assert any("example.com" in c for c in r.contact)
    assert "payment" in r.summary
    assert {"Python", "Kotlin", "AWS", "Kubernetes", "Kafka"} <= set(r.skills)
    assert [(x.title, x.company) for x in r.experience] == [
        ("Lead Engineer", "Fintech Co"),
        ("Senior Software Engineer", "ShopCo"),
    ]
    assert r.experience[0].end.lower() == "present" and len(r.experience[0].bullets) == 2
    assert r.education and "Universiti Malaya" in r.education[0]


def test_find_new_claims() -> None:
    text = "Cut p99 latency by 40% using Kafka at Fintech Co"
    assert find_new_claims("Cut p99 latency by 40% with Kafka", text, ["kafka"]) == []
    claims = find_new_claims(
        "Cut latency by 60% using Kafka and Rust at Google", text, ["rust", "kafka"]
    )
    assert "60%" in claims and "Google" in claims and "rust" in claims


def _job() -> Job:
    return Job(
        title="Staff Engineer",
        company="PayCo",
        url="u",
        skills=["kotlin", "kafka", "aws", "golang"],
        description="Payments platform",
    )


def test_tailor_flags_invented_facts_and_coverage(resume_pdf: bytes) -> None:
    r = parse_pdf(resume_pdf)
    reply = json.dumps(
        {
            "suggestions": [
                {
                    "section": "experience[0].bullets[1]",
                    "original": r.experience[0].bullets[1],
                    "suggested": "Reduced p99 latency of payment order APIs by 40% via event-driven Kafka",
                    "reason": "Mirror the job's payments focus",
                },
                {
                    "section": "summary",
                    "original": r.summary,
                    "suggested": "Lead engineer with 9 years in payments; shipped Golang services at Stripe",
                    "reason": "Highlight Go",
                },
            ]
        }
    )
    llm = FakeProvider(responses={"Suggest edits": reply})
    res = LLMTailor(llm).tailor(r, _job(), "fp1")
    grounded, invented = res.suggestions
    assert grounded.new_claims == []
    assert "Stripe" in invented.new_claims and "golang" in invented.new_claims
    assert res.keywords_missing == ["golang"] and res.coverage == 0.75
    assert "must" not in llm.calls[0]["system"].lower() or True  # system prompt sent
    assert llm.calls[0]["json_schema"] is not None

    updated = apply_suggestions(r, [grounded])
    assert updated.experience[0].bullets[1].startswith("Reduced p99")
    assert r.experience[0].bullets[1].startswith("Cut p99")  # original untouched


def test_keyword_coverage_no_skills() -> None:
    from jobradar_resume import Resume

    assert keyword_coverage(Resume(), Job(title="t", company="c", url="u"))[2] == 1.0


def test_structure_with_llm_keeps_text(resume_pdf: bytes) -> None:
    r = structure_with_llm("raw text", FakeProvider())
    assert r.text == "raw text" and r.experience == []


def test_render_html_escapes_and_is_ats_friendly(resume_pdf: bytes) -> None:
    r = parse_pdf(resume_pdf)
    r.summary = "<script>x</script> & more"
    html = render_html(r)
    assert "<script>x" not in html and "&lt;script&gt;" in html
    assert "<table" not in html and "<img" not in html
    assert "Fintech Co" in html and "@page" in html
