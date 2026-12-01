from datetime import date

from jobradar_career_match import RulesCareerMatcher, extract_evidence, years_of_experience
from jobradar_core.contracts import CareerMatcher
from jobradar_core.models import Level

TODAY = date(2026, 12, 1)

IC_LEAD = """Alex Tan
Lead Software Engineer
alex@example.com
EXPERIENCE
Lead Engineer at Fintech Co  Jan 2021 - Present
- Led a team of 6 engineers building the portfolio rebalancing service
- Architected the event-driven order pipeline on Kafka, adopted across teams
- Cut p99 latency of order APIs by 40%
- Mentored 4 engineers; ran system design reviews for the platform team
Senior Software Engineer at ShopCo  2016 - 2020
- Built checkout microservices in Kotlin handling 2M orders per month
- Worked with product managers on the checkout roadmap
SKILLS
Python, Kotlin, AWS, Kubernetes, Kafka
"""

MANAGER = """Sam Lee
Head of Engineering
EXPERIENCE
Head of Engineering at PayCo  2019 - Present
- Managed 4 engineering managers across 5 teams (org of 40)
- Hired 25 engineers and built the platform org
- Owned the engineering budget and the annual roadmap with the executive team
- Set technical strategy for payments; partnered with business stakeholders
Engineering Manager at ShopCo  2013 - 2019
- Managed a team of 8, ran performance reviews, coached two new leads
"""


def test_years_and_current_title() -> None:
    ev = extract_evidence(IC_LEAD, today=TODAY)
    assert ev.years == 10 and ev.current_title == "Lead Engineer" and ev.current_level == "lead"
    assert years_of_experience("no dates here") is None


def test_ic_lead_ranks_staff_and_lead_highest_with_quotes() -> None:
    m = RulesCareerMatcher()
    assert isinstance(m, CareerMatcher)
    fits = m.match({"text": IC_LEAD})
    top = [f.level for f in fits[:3]]
    assert Level.STAFF in top and Level.LEAD in top
    staff = next(f for f in fits if f.level is Level.STAFF)
    assert staff.score >= 70 and staff.title == "Staff Engineer"
    assert any("“Architected the event-driven" in r for r in staff.reasons)
    head = next(f for f in fits if f.level is Level.HEAD)
    assert head.score < staff.score and head.note and "stretch" in head.note
    assert any("managing managers" in g for g in head.gaps)
    senior = next(f for f in fits if f.level is Level.SENIOR)
    assert senior.score <= 75 and senior.note == "a step below your current level"


def test_manager_ranks_management_track() -> None:
    fits = RulesCareerMatcher().match({"text": MANAGER})
    assert fits[0].level in {Level.HEAD, Level.SENIOR_MANAGER}
    head = next(f for f in fits if f.level is Level.HEAD)
    assert head.score >= 75 and any("budget" in r for r in head.reasons)
    principal = next(f for f in fits if f.level is Level.PRINCIPAL)
    assert principal.score < head.score


def test_structured_resume_without_text() -> None:
    fits = RulesCareerMatcher().match(
        {
            "experience": [
                {
                    "title": "Staff Engineer",
                    "company": "X",
                    "start": "2014",
                    "end": "Present",
                    "bullets": ["Architected the platform used across teams", "Mentored engineers"],
                }
            ]
        }
    )
    assert fits and all(0 <= f.score <= 100 for f in fits)


def test_skills_vocab() -> None:
    ev = extract_evidence(IC_LEAD, {"kafka": ["kafka"], "go": ["golang"]}, today=TODAY)
    assert ev.skills == ["kafka"]
