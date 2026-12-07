import json
from datetime import date
from pathlib import Path

import pytest
import respx
from jobradar_core.models import Country, SalaryPeriod, SearchQuery
from jobradar_core.testing import check_job_source
from jobradar_sources_mcf import MyCareersFutureSource

FX = json.loads(
    (Path(__file__).parent / "fixtures" / "mcf_staff_engineer.json").read_text(encoding="utf-8")
)
Q = SearchQuery(title="staff engineer", country=Country.SG, posted_within_days=3650)


@respx.mock
def test_maps_results() -> None:
    respx.get("https://api.mycareersfuture.gov.sg/v2/jobs").respond(json=FX)
    jobs = check_job_source(MyCareersFutureSource(page_size=100), Q)
    assert jobs
    with_sal = [j for j in jobs if j.salary_min]
    assert with_sal and all(j.salary_currency == "SGD" for j in with_sal)
    assert all(j.salary_period is SalaryPeriod.MONTHLY for j in with_sal)
    assert all(j.url.startswith("https://www.mycareersfuture.gov.sg/") for j in jobs)
    assert not any(j.company.isupper() and len(j.company) > 4 for j in jobs)


@respx.mock
def test_non_sg_query_is_skipped() -> None:
    route = respx.get("https://api.mycareersfuture.gov.sg/v2/jobs").respond(json=FX)
    q = SearchQuery(title="x", country=Country.MY)
    assert list(MyCareersFutureSource().search(q)) == []
    assert route.call_count == 0


@respx.mock
def test_paginates_until_short_page() -> None:
    route = respx.get("https://api.mycareersfuture.gov.sg/v2/jobs").respond(json=FX)
    n = len(FX["results"])
    src = MyCareersFutureSource(page_size=n, max_pages=3, min_interval=0)
    assert len(list(src.search(Q))) == 3 * n
    assert route.call_count == 3


@pytest.mark.parametrize("days", [0])
@respx.mock
def test_old_postings_filtered(days: int) -> None:
    respx.get("https://api.mycareersfuture.gov.sg/v2/jobs").respond(json=FX)
    q = SearchQuery(title="x", country=Country.SG, posted_within_days=days)
    jobs = list(MyCareersFutureSource().search(q))
    assert all(j.posted_at and j.posted_at.date() >= date.today() for j in jobs)
