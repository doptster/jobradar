import pytest
from jobradar_core.contracts import Normalizer
from jobradar_core.models import Country, RawJob, SalaryPeriod, WorkMode
from jobradar_normalizer import DefaultNormalizer, html_to_text, parse_salary_text

N = DefaultNormalizer(currency="MYR", fx={"SGD": 1.3, "MYR": 4.3, "CAD": 1.4})


def raw(**kw: object) -> RawJob:
    base: dict[str, object] = dict(
        source="t", external_id="1", url="u", title="Staff Engineer", company="Acme"
    )
    return RawJob.model_validate(base | kw)


def test_contract() -> None:
    assert isinstance(N, Normalizer)


@pytest.mark.parametrize(
    ("loc", "country", "city"),
    [
        ("Kuala Lumpur, Malaysia", Country.MY, "Kuala Lumpur"),
        ("Shah Alam, Selangor, Malaysia", Country.MY, "Shah Alam"),
        ("Singapore", Country.SG, None),
        ("Hong Kong; Singapore", Country.SG, None),
        ("Remote - Malaysia", Country.MY, None),
        ("CA - Toronto", Country.OTHER, None),
        # areas LinkedIn alerts name instead of the city
        ("Mid Valley City (Hybrid)", Country.MY, "Mid Valley"),
        ("Kota Damansara (Hybrid)", Country.MY, "Kota Damansara"),
        ("Damansara Heights, Kuala Lumpur", Country.MY, "Kuala Lumpur"),
        ("Bukit Jalil (On-site)", Country.MY, "Bukit Jalil"),
        ("Klang Valley", Country.MY, None),
        ("Changi (On-site)", Country.SG, "Changi"),
        ("Vietnam (Remote)", Country.OTHER, None),
        # whole words only: "Tuas" is not inside "Virtuasoft"
        ("Virtuasoft HQ", Country.OTHER, None),
    ],
)
def test_location(loc: str, country: Country, city: str | None) -> None:
    j = N.normalize(raw(location=loc))
    assert (j.country, j.city) == (country, city)


def test_remote_and_hybrid() -> None:
    assert N.normalize(raw(location="Remote, Singapore")).work_mode is WorkMode.REMOTE
    assert N.normalize(raw(payload={"workplaceType": "Hybrid"})).work_mode is WorkMode.HYBRID


def test_sgd_monthly_converted_to_myr() -> None:
    j = N.normalize(
        raw(
            salary_min=13000,
            salary_max=26000,
            salary_currency="SGD",
            salary_period=SalaryPeriod.MONTHLY,
        )
    )
    assert j.salary and (j.salary.currency, j.salary.min, j.salary.max) == ("MYR", 43000, 86000)


def test_annual_text_becomes_monthly() -> None:
    j = N.normalize(raw(salary_text="CA$420K - CA$504K"))
    assert j.salary and j.salary.period is SalaryPeriod.MONTHLY
    assert j.salary.min == pytest.approx(420000 / 1.4 * 4.3 / 12, rel=1e-3)


def test_unknown_currency_is_dropped() -> None:
    assert N.normalize(raw(salary_min=1, salary_max=2, salary_currency="XYZ")).salary is None


def test_parse_salary_text() -> None:
    assert parse_salary_text("SGD 8,000 - 12,000 per month")[:3] == (8000, 12000, "SGD")
    assert parse_salary_text("RM 15k\u201320k")[:3] == (15000, 20000, "MYR")
    assert parse_salary_text("Competitive")[0] is None


def test_html_to_text() -> None:
    s = (
        "&lt;p&gt;Hello&amp;nbsp;&lt;b&gt;world&lt;/b&gt;&lt;/p&gt;"
        "&lt;ul&gt;&lt;li&gt;Go&lt;/li&gt;&lt;/ul&gt;"
    )
    assert html_to_text(s) == "Hello\xa0world\n\nGo"


def test_keeps_local_currency_view() -> None:
    j = N.normalize(
        raw(
            location="Singapore",
            salary_min=12000,
            salary_max=18000,
            salary_currency="SGD",
            salary_period=SalaryPeriod.MONTHLY,
        )
    )
    assert j.salary and (j.salary.local_currency, j.salary.local_min, j.salary.local_max) == (
        "SGD",
        12000,
        18000,
    )
    assert j.salary.currency == "MYR"


def test_local_view_is_monthly_for_annual() -> None:
    j = N.normalize(
        raw(
            salary_min=120000,
            salary_max=180000,
            salary_currency="SGD",
            salary_period=SalaryPeriod.ANNUAL,
        )
    )
    assert j.salary and (j.salary.local_min, j.salary.local_max) == (10000, 15000)
