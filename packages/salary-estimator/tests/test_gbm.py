import random

import pytest
from jobradar_core.models import Country, Job, Level, SalaryRange, SalarySource
from jobradar_core.testing import check_salary_estimator
from jobradar_salary_estimator import GBMSalaryEstimator, MedianSalaryEstimator

BASE = {Level.SENIOR: 20000, Level.LEAD: 26000, Level.STAFF: 32000, Level.HEAD: 45000}


def synth(n: int, seed: int = 1) -> list[Job]:
    """Salary driven by level (+country, +kubernetes premium) with noise."""
    rnd = random.Random(seed)
    out = []
    for i in range(n):
        lvl = rnd.choice(list(BASE))
        country = rnd.choice([Country.SG, Country.MY])
        k8s = rnd.random() < 0.5
        mid = BASE[lvl] * (1.6 if country is Country.SG else 1.0) * (1.1 if k8s else 1.0)
        mid *= rnd.uniform(0.85, 1.15)
        out.append(
            Job(
                title=f"t{i}",
                company="c",
                url="u",
                country=country,
                level=lvl,
                title_family="engineering",
                skills=["python"] + (["kubernetes"] if k8s else []),
                salary=SalaryRange(currency="MYR", min=mid * 0.9, max=mid * 1.1),
            )
        )
    return out


def target(lvl: Level, country: Country) -> Job:
    return Job(
        title="x",
        company="c",
        url="u",
        country=country,
        level=lvl,
        title_family="engineering",
        skills=["python"],
    )


def test_contract() -> None:
    check_salary_estimator(GBMSalaryEstimator(), synth(300), target(Level.STAFF, Country.SG))
    check_salary_estimator(MedianSalaryEstimator(), synth(300), target(Level.STAFF, Country.SG))


def test_learns_level_and_country_and_beats_median_baseline() -> None:
    train, test = synth(600, seed=1), synth(200, seed=2)
    gbm, med = GBMSalaryEstimator(), MedianSalaryEstimator()
    gbm.fit(train)
    med.fit(train)

    def mae(est: GBMSalaryEstimator | MedianSalaryEstimator) -> float:
        errs = []
        for j in test:
            truth = (j.salary.min + j.salary.max) / 2  # type: ignore[union-attr,operator]
            r = est.estimate(j.model_copy(update={"salary": None}), "MYR")
            assert r is not None and r.p50 is not None
            errs.append(abs(r.p50 - truth) / truth)
        return sum(errs) / len(errs)

    assert mae(gbm) < 0.12
    assert mae(gbm) < mae(med)
    sg = gbm.estimate(target(Level.STAFF, Country.SG), "MYR")
    my = gbm.estimate(target(Level.STAFF, Country.MY), "MYR")
    lead = gbm.estimate(target(Level.LEAD, Country.MY), "MYR")
    assert sg and my and lead and sg.p50 and my.p50 and lead.p50
    assert sg.p50 > my.p50 > lead.p50
    assert sg.source is SalarySource.ESTIMATED and sg.estimator == "gbm@0.2.0"


def test_cold_start_uses_medians_with_lower_confidence() -> None:
    est = GBMSalaryEstimator(min_train=60)
    est.fit(synth(50))
    r = est.estimate(target(Level.STAFF, Country.SG), "MYR")
    assert r is not None and r.confidence.value in {"low", "medium"}


def test_no_data_returns_none_and_currency_mismatch_returns_none() -> None:
    est = GBMSalaryEstimator()
    est.fit([])
    assert est.estimate(target(Level.STAFF, Country.SG), "MYR") is None
    est.fit(synth(100))
    assert est.estimate(target(Level.STAFF, Country.SG), "SGD") is None


@pytest.mark.parametrize("n", [250])
def test_confidence_medium_with_moderate_clean_data(n: int) -> None:
    est = GBMSalaryEstimator()
    est.fit(synth(n))
    r = est.estimate(target(Level.SENIOR, Country.MY), "MYR")
    assert r is not None and r.confidence.value == "medium"


def test_no_estimate_for_market_without_data() -> None:
    sg_only = [j for j in synth(300) if j.country is Country.SG]
    est = GBMSalaryEstimator()
    est.fit(sg_only)
    assert est.estimate(target(Level.STAFF, Country.SG), "MYR") is not None
    assert est.estimate(target(Level.STAFF, Country.MY), "MYR") is None


def test_small_market_is_not_pulled_towards_the_big_one() -> None:
    """300 SG rows and 20 MY rows (MY pays ~1/1.6 of SG): MY estimates must stay near MY pay,
    not drift towards Singapore's. Real data looks like this: MyCareersFuture vs a few MY
    salaries from alerts and your own data points."""
    rows = synth(600, seed=5)
    data = [j for j in rows if j.country is Country.SG][:300] + [
        j for j in rows if j.country is Country.MY
    ][:20]
    est = GBMSalaryEstimator()
    est.fit(data)
    for lvl in (Level.SENIOR, Level.STAFF):
        r = est.estimate(target(lvl, Country.MY), "MYR")
        assert r is not None and r.p50 is not None
        true = BASE[lvl] * 1.05  # half the rows carry the kubernetes premium
        assert abs(r.p50 / true - 1) < 0.25, (lvl, r.p50, true)


def test_small_market_without_descriptions_uses_its_own_salaries() -> None:
    """The real case: MY rows come from alert emails and data points (no description, so
    no skills); MY jobs to estimate do have skills. Estimates must come from MY pay."""
    rows = synth(600, seed=7)
    sg = [j for j in rows if j.country is Country.SG][:300]
    my = [j.model_copy(update={"skills": []}) for j in rows if j.country is Country.MY][:25]
    est = GBMSalaryEstimator()
    est.fit(sg + my)
    t = target(Level.STAFF, Country.MY).model_copy(update={"skills": ["python", "kubernetes"]})
    r = est.estimate(t, "MYR")
    assert r is not None and r.p50 is not None and r.confidence.value == "low"
    my_staff = sorted(
        (j.salary.min + j.salary.max) / 2 for j in my if j.level is Level.STAFF and j.salary
    )
    assert r.p50 < BASE[Level.STAFF] * 1.3  # nowhere near SG pay (x1.6)
    assert my_staff[0] * 0.8 <= r.p50 <= my_staff[-1] * 1.2
