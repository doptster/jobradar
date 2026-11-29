import json

from jobradar_apply_assist import ApplyAssistant, salary_answer
from jobradar_core.config import AppConfig
from jobradar_core.models import Job, SalaryRange, SalarySource
from jobradar_llm.fake import FakeProvider

CFG = AppConfig.model_validate(
    {
        "search": {
            "titles": ["Lead Engineer"],
            "regions": [{"country": "MY"}],
            "salary": {"currency": "MYR", "min_monthly": 20000},
        },
    }
)


def job(**kw: object) -> Job:
    return Job.model_validate(
        {
            "title": "Staff Engineer",
            "company": "PayCo",
            "url": "https://jobs.example/1",
            "description": "Payments",
        }
        | kw
    )


def test_salary_answer_anchors_on_band_and_floor() -> None:
    est = SalaryRange(
        currency="MYR", min=22000, max=30000, p50=26000, source=SalarySource.ESTIMATED
    )
    a = salary_answer(CFG, job(salary_estimate=est))
    assert a and a.answer.startswith("MYR 28,000") and a.source == "estimate"
    low = SalaryRange(currency="MYR", min=9000, max=12000)
    assert salary_answer(CFG, job(salary=low)).answer.startswith("MYR 20,000")  # type: ignore[union-attr]
    assert salary_answer(CFG, job()).source == "config"  # type: ignore[union-attr]


def test_pack_with_llm() -> None:
    llm = FakeProvider(
        responses={
            "cover letter": "I'd like to join PayCo as Staff Engineer.",
            "Draft 2-4": json.dumps(
                {
                    "why_role": "Payments scale.",
                    "why_company": "",
                    "relevant_project": "Rebalancing service.",
                }
            ),
        }
    )
    pack = ApplyAssistant(CFG, llm).build(job(), "resume text", {"Notice period": "1 month"})
    assert pack.cover_letter.startswith("I'd like")
    qs = {a.question: a for a in pack.answers}
    assert qs["Notice period"].needs_review is False
    assert "Why are you interested in this role?" in qs
    assert not any("work at" in q for q in qs)  # empty answers dropped
    assert pack.apply_url in pack.checklist[3]
    assert all("resume text" in c["messages"][0].content for c in llm.calls)


def test_pack_without_llm_still_useful() -> None:
    pack = ApplyAssistant(CFG, None).build(job(), "x")
    assert pack.cover_letter == "" and pack.answers[0].question == "Expected monthly salary"
