"""Worked examples, computed by hand from the published tables (see offers.yaml)."""

import pytest
from jobradar_offers import Offer, compare, rules, take_home, tax_on


def test_published_bracket_totals() -> None:
    # LHDN (YA 2023 on): tax on the first RM100,000 is RM9,400; IRAS: on the first S$80,000 is S$3,350
    # and on the first S$120,000 is S$7,950
    assert tax_on(100_000, rules()["MY"]["brackets"]) == pytest.approx(9_400)
    assert tax_on(80_000, rules()["SG"]["brackets"]) == pytest.approx(3_350)
    assert tax_on(120_000, rules()["SG"]["brackets"]) == pytest.approx(7_950)
    assert tax_on(0, rules()["SG"]["brackets"]) == 0


def test_malaysia_rm20k_a_month() -> None:
    t = take_home(Offer(id="a", label="KL", country="MY", base_monthly=20_000))
    assert t.gross == 240_000
    assert t.retirement == pytest.approx(26_400)  # EPF 11%, no ceiling
    assert t.social == pytest.approx(504)  # SOCSO 0.5% + EIS 0.2% of RM6,000, x12
    # chargeable 240,000 - 9,000 personal - 4,000 EPF relief = 227,000
    assert t.tax == pytest.approx(9_400 + 0.25 * 127_000)
    assert t.net == pytest.approx(240_000 - 26_400 - 504 - 41_150)  # tax 41,150


def test_malaysia_low_income_rebate() -> None:
    t = take_home(Offer(id="b", label="x", country="MY", base_monthly=3_000))
    # 36,000 - 9,000 - 3,960 EPF = 23,040 chargeable: 150 + 3% of 3,040 = 241.2, minus RM400
    assert t.tax == 0


def test_singapore_citizen_with_13th_month() -> None:
    t = take_home(Offer(id="c", label="SG", country="SG", base_monthly=10_000, months_per_year=13))
    assert t.gross == 130_000
    # CPF 20% on S$8,000 a month (96,000) + on S$6,000 of the 13th month (102,000 cap)
    assert t.retirement == pytest.approx(20_400)
    # chargeable 130,000 - 1,000 - 20,400 = 108,600
    assert t.tax == pytest.approx(3_350 + 0.115 * 28_600)
    assert any("stops at SGD 8,000" in n for n in t.notes)


def test_singapore_on_an_employment_pass_has_no_cpf() -> None:
    t = take_home(
        Offer(
            id="d", label="SG EP", country="SG", base_monthly=10_000, months_per_year=13, on_ep=True
        )
    )
    assert t.retirement == 0
    assert t.tax == pytest.approx(7_950 + 0.15 * 9_000)  # chargeable 129,000
    assert t.net == pytest.approx(130_000 - 9_300)
    assert any("Employment Pass" in n for n in t.notes)


def test_compare_in_your_currency_after_your_costs() -> None:
    my = Offer(id="my", label="KL offer", country="MY", base_monthly=20_000, costs_monthly=3_000)
    sg = Offer(
        id="sg",
        label="SG offer",
        country="SG",
        base_monthly=13_000,
        on_ep=True,
        costs_monthly=7_000,
    )
    c = compare([my, sg], "MYR")
    kl, s = c.rows
    assert kl.gross == 240_000 and kl.left == pytest.approx(kl.net - 36_000)
    assert s.gross > kl.gross and s.result.currency == "SGD"
    assert any("SG offer pays" in n and "after tax and your costs" in n for n in c.notes)
    assert set(c.sources) == {"MY", "SG"} and all(
        x["url"].startswith("https://") for x in c.sources["SG"]
    )


def test_offer_in_another_currency_uses_the_countrys_rules() -> None:
    usd = take_home(
        Offer(id="u", label="x", country="SG", currency="USD", base_monthly=7_692.31, on_ep=True)
    )
    sgd = take_home(Offer(id="s", label="x", country="SG", base_monthly=10_000, on_ep=True))
    assert usd.currency == "USD" and usd.gross == pytest.approx(92_307.72, abs=0.1)
    assert usd.effective_tax_rate == pytest.approx(sgd.effective_tax_rate, abs=0.001)
