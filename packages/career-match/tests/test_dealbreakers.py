from jobradar_career_match import dealbreaker_labels, dealbreakers


def keys(title: str, jd: str) -> list[str]:
    return [d.key for d in dealbreakers(title, jd)]


def test_each_dealbreaker() -> None:
    assert keys("Lead AI Engineer (12 months contract)", "") == ["contract"]
    assert keys("Engineer", "This is a 6-month contract with a view to extend.") == ["contract"]
    assert keys("Engineer", "We sign contracts with our customers across Asia.") == []
    assert keys("Engineer", "This role is fully onsite in our KL office.") == ["onsite_only"]
    assert keys("Engineer", "5 days a week in the office.") == ["onsite_only"]
    assert keys("Engineer", "Hybrid: 3 days in office, no remote Fridays.") == []
    assert keys("Full Stack Lead (Onsite)", "") == ["onsite_only"]
    assert keys("SRE", "You will join the on-call rotation.") == ["on_call"]
    assert keys("SRE", "No on-call for this role.") == []
    assert keys("Solutions Lead", "Travel up to 50% across APAC.") == ["travel"]
    assert keys("Solutions Lead", "Travel up to 20% across APAC.") == []
    assert keys(
        "Engineer", "We are a seed-funded startup; you'd be our first engineering hire."
    ) == ["startup"]
    assert keys("Engineer", "Join a Fortune 500 company with 40,000+ employees.") == ["large_corp"]


def test_quote_and_order() -> None:
    got = dealbreakers(
        "Platform Engineer (Contract)",
        "About the role\n- Be part of the on-call rotation.\n- Fully on-site in Penang.",
    )
    assert [d.key for d in got] == ["contract", "onsite_only", "on_call"]
    assert got[2].quote == "Be part of the on-call rotation."
    assert got[0].label == dealbreaker_labels()["contract"] == "Contract / fixed-term"


def test_customers_being_large_is_not_the_company_being_large() -> None:
    assert keys("Engineer", "Our platform is used by more than 50% of the Fortune 500.") == []
