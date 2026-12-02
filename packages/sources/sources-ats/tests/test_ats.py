import json
from pathlib import Path

import httpx
import pytest
import respx
from jobradar_core.models import Country, SalaryPeriod
from jobradar_core.testing import check_job_source
from jobradar_sources_ats import (
    AshbySource,
    GreenhouseSource,
    LeverSource,
    SmartRecruitersSource,
)
from jobradar_sources_ats._http import PoliteClient

FX = Path(__file__).parent / "fixtures"


def load(name: str) -> object:
    return json.loads((FX / name).read_text())


def fast() -> PoliteClient:
    return PoliteClient(min_interval=0)


@respx.mock
def test_greenhouse() -> None:
    respx.get("https://boards-api.greenhouse.io/v1/boards/xendit/jobs").respond(
        json=load("greenhouse_xendit.json")
    )
    jobs = check_job_source(GreenhouseSource(boards=["xendit"], client=fast()))
    j = next(j for j in jobs if j.title == "Principal Solutions Engineer")
    assert j.company == "Xendit" and j.location == "Singapore, Singapore"
    assert j.external_id.startswith("xendit:") and j.posted_at is not None
    assert "&lt;" in j.description  # still escaped; normalizer unescapes


@respx.mock
def test_lever_salary_and_country() -> None:
    respx.get("https://api.lever.co/v0/postings/ninjavan").respond(json=load("lever_ninjavan.json"))
    jobs = check_job_source(
        LeverSource(boards=["ninjavan"], names={"ninjavan": "Ninja Van"}, client=fast())
    )
    j = next(j for j in jobs if j.salary_min == 2000)
    assert (j.salary_currency, j.salary_period, j.country_hint) == (
        "MYR",
        SalaryPeriod.MONTHLY,
        Country.MY,
    )
    assert j.company == "Ninja Van"


@respx.mock
def test_ashby_compensation() -> None:
    respx.get("https://api.ashbyhq.com/posting-api/job-board/airwallex").respond(
        json=load("ashby_airwallex.json")
    )
    jobs = check_job_source(AshbySource(boards=["airwallex"], client=fast()))
    ca = next(j for j in jobs if "Canada" in j.title)
    assert (ca.salary_min, ca.salary_currency, ca.salary_period) == (
        400000,
        "CAD",
        SalaryPeriod.ANNUAL,
    )
    assert any(j.location and "Singapore" in j.location for j in jobs)


@respx.mock
def test_one_bad_board_is_skipped() -> None:
    respx.get("https://boards-api.greenhouse.io/v1/boards/xendit/jobs").respond(
        json=load("greenhouse_xendit.json")
    )
    respx.get("https://boards-api.greenhouse.io/v1/boards/nope/jobs").respond(404)
    src = GreenhouseSource(boards=["nope", "xendit"], client=fast())
    assert len(check_job_source(src)) == 4
    assert "nope" in src.board_errors


@respx.mock
def test_all_boards_failing_raises() -> None:
    respx.get("https://boards-api.greenhouse.io/v1/boards/nope/jobs").respond(404)
    with pytest.raises(RuntimeError):
        check_job_source(GreenhouseSource(boards=["nope"], client=fast()))


@respx.mock
def test_retries_on_429() -> None:
    route = respx.get("https://api.lever.co/v0/postings/x").mock(
        side_effect=[
            httpx.Response(429, headers={"Retry-After": "0"}),
            httpx.Response(200, json=[]),
        ]
    )
    assert list(LeverSource(boards=["x"], client=fast()).fetch_board("x")) == []
    assert route.call_count == 2


@respx.mock
def test_smartrecruiters_country_paging_and_functions() -> None:
    base = "https://api.smartrecruiters.com/v1/companies/Grab/postings"
    listing = load("smartrecruiters_grab_list.json")
    respx.get(base, params={"country": "my"}).respond(json=listing)
    respx.get(base, params={"country": "sg"}).respond(json={"totalFound": 0, "content": []})
    for p in listing["content"]:  # type: ignore[index]
        respx.get(f"{base}/{p['id']}").respond(json=load(f"smartrecruiters_grab_{p['id']}.json"))
    jobs = check_job_source(SmartRecruitersSource(boards=["Grab"], client=fast()))
    # only engineering / IT ads are fetched by default (the other two are sales and marketing)
    assert [j.title for j in jobs] == ["Senior Data Engineer"]
    j = jobs[0]
    assert j.company == "Grab" and j.location == "Petaling Jaya, Malaysia"
    assert j.url.startswith("https://jobs.smartrecruiters.com/Grab/") and len(j.description) > 500
    assert j.posted_at is not None and j.external_id.startswith("Grab:")
    every = SmartRecruitersSource(boards=["Grab"], functions=[], client=fast())
    assert len(list(every.search(None))) == 3  # type: ignore[arg-type]
