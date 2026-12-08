from datetime import UTC, datetime, timedelta

from jobradar_core.config import SearchPrefs
from jobradar_core.models import (
    Country,
    Job,
    Level,
    Profile,
    SalaryRange,
    SalarySource,
    WorkMode,
)
from jobradar_core.testing import check_fit_scorer
from jobradar_fit_score import RuleScorer

PREFS = SearchPrefs.model_validate(
    {
        "titles": ["Lead Engineer"],
        "levels": ["lead", "staff", "head"],
        "regions": [{"country": "MY", "cities": ["Kuala Lumpur"]}, {"country": "SG"}],
        "salary": {"currency": "MYR", "min_monthly": 20000},
        "nice_to_have": ["kubernetes"],
    }
)
ME = Profile(skills=["python", "aws", "kotlin"])


def job(**kw: object) -> Job:
    base: dict[str, object] = dict(
        title="Staff Engineer",
        company="Acme",
        url="u",
        country=Country.MY,
        city="Kuala Lumpur",
        level=Level.STAFF,
        skills=["python", "aws", "kubernetes"],
        salary=SalaryRange(currency="MYR", min=22000, max=30000),
        posted_at=datetime.now(UTC) - timedelta(days=2),
    )
    return Job.model_validate(base | kw)


def test_contract() -> None:
    check_fit_scorer(RuleScorer(), ME, PREFS, job())


def test_perfect_match_scores_high_with_reasons() -> None:
    fs = RuleScorer().score(ME, PREFS, job())
    assert fs.score >= 95
    assert any("Skills" in r for r in fs.reasons) and any("Kuala Lumpur" in r for r in fs.reasons)


def test_each_component_moves_score() -> None:
    s = RuleScorer()
    base = s.score(ME, PREFS, job()).score
    assert s.score(ME, PREFS, job(level=Level.JUNIOR)).score < base
    assert s.score(ME, PREFS, job(skills=["rust", "elixir"])).score < base
    low = SalaryRange(currency="MYR", min=8000, max=10000)
    assert s.score(ME, PREFS, job(salary=low)).score < base
    assert s.score(ME, PREFS, job(country=Country.OTHER, city=None)).score < base
    old = datetime.now(UTC) - timedelta(days=90)
    assert s.score(ME, PREFS, job(posted_at=old)).score < base


def test_estimated_salary_used_and_labelled() -> None:
    est = SalaryRange(currency="MYR", min=25000, max=32000, source=SalarySource.ESTIMATED)
    fs = RuleScorer().score(ME, PREFS, job(salary=None, salary_estimate=est))
    assert fs.components["salary"] == 1.0
    assert any("estimated" in r for r in fs.reasons)


def test_derived_estimate_below_floor_scores_like_unknown_pay() -> None:
    rough = SalaryRange(
        currency="MYR",
        min=9000,
        max=13000,
        source=SalarySource.ESTIMATED,
        derived_from="SG",
        derived_ratio=0.4,
    )
    unknown = RuleScorer().score(ME, PREFS, job(salary=None, salary_estimate=None))
    fs = RuleScorer().score(ME, PREFS, job(salary=None, salary_estimate=rough))
    assert fs.components["salary"] == unknown.components["salary"] == 0.5
    assert any("rough estimate from SG pay" in r and "not listed" in r for r in fs.reasons)


def test_missing_must_have_halves_score() -> None:
    prefs = PREFS.model_copy(update={"must_have": ["fintech"]})
    a = RuleScorer().score(ME, PREFS, job()).score
    b = RuleScorer().score(ME, prefs, job()).score
    assert b == round(a / 2, 1) or abs(b - a / 2) < 0.2


def test_remote_outside_countries_partial_credit() -> None:
    fs = RuleScorer().score(
        ME, PREFS, job(country=Country.OTHER, city=None, work_mode=WorkMode.REMOTE)
    )
    assert fs.components["location"] == 0.7


def test_custom_weights_normalised() -> None:
    s = RuleScorer(
        weights={
            "skills": 1.0,
            "level": 0,
            "salary": 0,
            "location": 0,
            "recency": 0,
            "experience": 0,
        }
    )
    assert s.score(ME, PREFS, job(skills=["python"])).score == 100


def test_required_years_parsing() -> None:
    from jobradar_fit_score.rule import required_years

    assert required_years("You have 8+ years of software engineering experience.") == 8
    assert required_years("Minimum of 5 years experience; 10+ years of experience preferred") == 10
    assert required_years("3-5 years of relevant experience") == 3
    assert required_years("Founded 120 years ago") is None


def test_experience_component_and_gaps() -> None:
    me = ME.model_copy(update={"years_experience": 6, "resume_text": "Built Kafka pipelines"})
    j = job(
        description="We need 8+ years of experience with Kafka and Go.",
        skills=["python", "kafka", "go"],
    )
    fs = RuleScorer().score(me, PREFS, j)
    assert fs.components["experience"] == 0.75
    assert fs.matched == ["python", "kafka"]  # kafka found in resume text, not the profile list
    assert fs.gaps[0] == "8+ years of experience (you have 6)" and "go" in fs.gaps
    senior = RuleScorer().score(me.model_copy(update={"years_experience": 12}), PREFS, j)
    assert senior.components["experience"] == 1.0 and senior.score > fs.score


def test_country_minimum_applies_to_that_country() -> None:
    from jobradar_core.config import CountryFloor
    from jobradar_core.fx import convert

    # SG minimum SGD 12,000 (~MYR 39k) vs an overall minimum of MYR 20,000
    sal = PREFS.salary.model_copy(update={"by_country": {"SG": CountryFloor(min_monthly=12000)}})
    prefs = PREFS.model_copy(update={"salary": sal})
    pay = SalaryRange(currency="MYR", min=25000, max=30000, source=SalarySource.LISTED)
    sg = RuleScorer().score(ME, prefs, job(country=Country.SG, city="Singapore", salary=pay))
    my = RuleScorer().score(ME, prefs, job(salary=pay))
    assert my.components["salary"] == 1.0  # MYR 30k clears the MY (overall) minimum
    assert sg.components["salary"] == round(30000 / convert(12000, "SGD", "MYR"), 3) or (
        sg.components["salary"] < 1.0
    )
    assert any("Below your SG minimum" in r for r in sg.reasons)


def _sg_floor_prefs() -> SearchPrefs:
    from jobradar_core.config import CountryFloor

    sal = PREFS.salary.model_copy(update={"by_country": {"SG": CountryFloor(min_monthly=12000)}})
    return PREFS.model_copy(update={"salary": sal})


def test_sg_pay_reason_uses_sgd_from_the_local_view() -> None:
    # SGD 8,000-9,000 stored as MYR with the SGD view kept for display
    pay = SalaryRange(
        currency="MYR", min=26154, max=29423, local_currency="SGD", local_min=8000, local_max=9000
    )
    fs = RuleScorer().score(
        ME, _sg_floor_prefs(), job(country=Country.SG, city="Singapore", salary=pay)
    )
    assert "Below your SG minimum: SGD 9,000/mo" in fs.reasons
    assert not any("MYR" in r for r in fs.reasons)


def test_sg_pay_reason_converts_when_no_local_view() -> None:
    from jobradar_core.fx import convert

    est = SalaryRange(currency="MYR", min=30000, max=35962, source=SalarySource.ESTIMATED)
    fs = RuleScorer().score(
        ME,
        _sg_floor_prefs(),
        job(country=Country.SG, city="Singapore", salary=None, salary_estimate=est),
    )
    sgd = convert(35962, "MYR", "SGD")
    assert sgd is not None
    assert f"Below your SG minimum: SGD {sgd:,.0f}/mo (estimated)" in fs.reasons


def test_sg_pay_above_minimum_shown_in_sgd_and_my_stays_myr() -> None:
    pay = SalaryRange(
        currency="MYR", min=49038, max=52308, local_currency="SGD", local_min=15000, local_max=16000
    )
    prefs = _sg_floor_prefs()
    sg = RuleScorer().score(ME, prefs, job(country=Country.SG, city="Singapore", salary=pay))
    assert "Pays up to SGD 16,000/mo" in sg.reasons
    my = RuleScorer().score(ME, prefs, job())
    assert "Pays up to MYR 30,000/mo" in my.reasons
