from jobradar_core.contracts import Deduper
from jobradar_core.models import Country, Job, SalaryRange
from jobradar_dedupe import FingerprintDeduper

D = FingerprintDeduper()


def j(title: str, company: str = "Xendit", src: str = "a:1", **kw: object) -> Job:
    return Job.model_validate(
        dict(title=title, company=company, url="u", country=Country.SG, sources=[src]) | kw
    )


def test_contract() -> None:
    assert isinstance(D, Deduper)


def test_exact_and_legal_suffix_merge() -> None:
    sal = SalaryRange(currency="MYR", min=1, max=2)
    out = D.dedupe(
        [
            j("Staff Engineer", src="greenhouse:1"),
            j("Staff Engineer", company="XENDIT PTE. LTD.", src="mcf:9", salary=sal),
        ],
        {},
    )
    assert len(out) == 1
    assert out[0].sources == ["greenhouse:1", "mcf:9"] and out[0].salary == sal


def test_near_duplicate_titles_merge() -> None:
    out = D.dedupe([j("Staff Engineer, Payments"), j("Staff Engineer - Payments", src="b:2")], {})
    assert len(out) == 1


def test_different_roles_stay_separate() -> None:
    out = D.dedupe([j("Staff Engineer, Payments"), j("Staff Engineer, Risk", src="b:2")], {})
    assert len(out) == 2


def test_existing_sources_are_kept() -> None:
    prev = j("Lead Engineer", src="old:1")
    out = D.dedupe([j("Lead Engineer", src="new:2")], {prev.fingerprint: prev})
    assert out[0].sources == ["new:2", "old:1"]


def test_legal_entity_alias_merges_board_and_government_listing() -> None:
    out = D.dedupe(
        [
            j(
                "Lead Software Engineer, Backend",
                company="Grab",
                src="smartrecruiters:1",
                city="Singapore",
            ),
            j(
                "Lead Software Engineer (Backend)",
                company="Grabtaxi Holdings Pte. Ltd.",
                src="mycareersfuture:9",
            ),
        ],
        {},
    )
    assert len(out) == 1 and out[0].sources == ["smartrecruiters:1", "mycareersfuture:9"]
    assert out[0].company == "Grab"  # the brand, not the legal entity
    # an alias never merges different roles at the same company
    two = D.dedupe(
        [j("Data Engineer", company="Grab"), j("Product Designer", company="Grabtaxi")], {}
    )
    assert len(two) == 2
