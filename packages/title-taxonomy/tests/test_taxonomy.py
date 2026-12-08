import pytest
from jobradar_core.models import Level, Track
from jobradar_core.testing import check_title_expander
from jobradar_title_taxonomy import TaxonomyExpander

T = TaxonomyExpander()


def test_contract() -> None:
    check_title_expander(T)


@pytest.mark.parametrize(
    ("title", "family", "level", "track"),
    [
        ("Lead Engineer", "engineering", Level.LEAD, Track.IC),
        ("Staff Software Engineer, Payments", "engineering", Level.STAFF, Track.IC),
        ("Sr. Backend Engineer (Golang)", "engineering", Level.SENIOR, Track.IC),
        ("Principal Engineer - Platform", "engineering", Level.PRINCIPAL, Track.IC),
        ("Engineering Manager, Risk", "engineering", Level.MANAGER, Track.MANAGEMENT),
        ("Senior Engineering Manager", "engineering", Level.SENIOR_MANAGER, Track.MANAGEMENT),
        ("Head of Engineering", "engineering", Level.HEAD, Track.MANAGEMENT),
        ("Director of Engineering, APAC", "engineering", Level.DIRECTOR, Track.MANAGEMENT),
        ("VP of Engineering", "engineering", Level.VP, Track.MANAGEMENT),
        ("CTO", "engineering", Level.CXO, Track.MANAGEMENT),
        ("Software Engineer", "engineering", Level.MID, Track.IC),
        ("Senior Data Scientist", "data", Level.SENIOR, Track.IC),
        ("Senior Product Manager", "product", Level.SENIOR, Track.IC),
        ("Staff Engineer (Design Verification)", None, Level.STAFF, Track.UNKNOWN),
        ("Civil Engineer", None, Level.UNKNOWN, Track.UNKNOWN),
        ("Sales Engineer", None, Level.UNKNOWN, Track.UNKNOWN),
        # titles from real alert emails that used to get no family
        ("Lead Software Engineer (Point of Sales)", "engineering", Level.LEAD, Track.IC),
        ("Head of Development", "engineering", Level.HEAD, Track.MANAGEMENT),
        ("Lead, Development", "engineering", Level.LEAD, Track.IC),
        ("Lead Analyst, IT Development", "engineering", Level.LEAD, Track.IC),
        ("Technical Development Lead, Cards (Microservices)", "engineering", Level.LEAD, Track.IC),
        ("Senior Lead Architect - Blockchain", "engineering", Level.LEAD, Track.IC),
        ("Engineering and Solutioning Lead", "engineering", Level.LEAD, Track.IC),
        ("Senior Embedded System Lead", "engineering", Level.LEAD, Track.IC),
        ("Senior Team Lead, Compliance Tech", "engineering", Level.LEAD, Track.IC),
        ("VPMS - Angularjs", "engineering", Level.MID, Track.IC),
        # look-alikes that stay out
        ("Head of Business Development", None, Level.HEAD, Track.MANAGEMENT),
        ("Learning & Development Lead", None, Level.LEAD, Track.UNKNOWN),
        ("Property Development Manager", None, Level.MANAGER, Track.MANAGEMENT),
        ("Landscape Architect", None, Level.UNKNOWN, Track.UNKNOWN),
        ("Technical Consultant", None, Level.UNKNOWN, Track.UNKNOWN),
    ],
)
def test_classify(title: str, family: str | None, level: Level, track: Track) -> None:
    info = T.classify(title)
    assert (info.family, info.level, info.track) == (family, level, track)


def test_expand_crosses_ic_and_management() -> None:
    out = T.expand(["Lead Engineer"], [Level.STAFF, Level.HEAD])
    assert out[0] == "Lead Engineer"
    assert "Staff Engineer" in out and "Head of Engineering" in out


def test_expand_defaults_to_neighbouring_levels() -> None:
    out = T.expand(["Lead Engineer"], [])
    assert "Senior Software Engineer" in out and "Staff Engineer" in out
    assert "CTO" not in out


def test_extra_titles_from_config() -> None:
    out = TaxonomyExpander(extra_titles={"staff": ["Staff SRE"]}).expand(
        ["Lead Engineer"], [Level.STAFF]
    )
    assert "Staff SRE" in out


def test_generic_engineer_needs_software_evidence() -> None:
    fab = "Lead wafer planning across front-end fabrication. Excel, SAP."
    swe = "Build microservices in Go on AWS with Kubernetes and PostgreSQL."
    assert T.classify("Staff Engineer", fab).family is None
    assert T.classify("Staff Engineer", swe).family == "engineering"
    assert T.classify("Staff Software Engineer", fab).family == "engineering"  # explicit title


def test_engineering_manager_needs_evidence_too() -> None:
    assert T.classify("Engineering Manager", "Lead the metal fabrication workshop.").family is None
    swe = "Lead 8 engineers building Kotlin microservices on AWS and Kubernetes."
    assert T.classify("Engineering Manager", swe).family == "engineering"


def test_head_of_engineering_described_in_delivery_terms_is_software() -> None:
    delivery = (
        "Own sprint cadences and release dates across squads. Implement pragmatic practices "
        "across CI/CD, testing, and code reviews. Review and debug code alongside the team. "
        "8+ years in software engineering."
    )
    info = T.classify("Head of Engineering", delivery)
    assert info.family == "engineering" and info.level.value == "head"
    # still not software: a plant's engineering head
    plant = "Lead the maintenance and production engineering teams at our palm oil mill."
    assert T.classify("Head of Engineering", plant).family is None
