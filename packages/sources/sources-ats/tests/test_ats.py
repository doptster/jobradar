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
    SuccessFactorsSource,
    WorkdaySource,
)
from jobradar_sources_ats._http import PoliteClient

FX = Path(__file__).parent / "fixtures"


def load(name: str) -> object:
    return json.loads((FX / name).read_text(encoding="utf-8"))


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


WD = "https://hp.wd5.myworkdayjobs.com/wday/cxs/hp/ExternalCareerSite"


@respx.mock
def test_workday_country_facet_title_filter_and_detail() -> None:
    from jobradar_sources_ats.workday import parse_board

    assert parse_board("hp/wd5/ExternalCareerSite") == ("hp", "wd5", "ExternalCareerSite")
    assert parse_board("https://intel.wd1.myworkdayjobs.com/en-US/External") == (
        "intel",
        "wd1",
        "External",
    )
    with pytest.raises(ValueError):
        parse_board("hp")
    listing = load("workday_hp_list.json")
    bodies: list[dict[str, object]] = []

    def jobs(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json=listing)

    respx.post(f"{WD}/jobs").mock(side_effect=jobs)
    detail = respx.get(url__startswith=f"{WD}/job/").respond(json=load("workday_hp_detail.json"))
    src = WorkdaySource(boards=["hp/wd5/ExternalCareerSite"], client=fast())
    out = check_job_source(src)
    # the second request filters on the site's own country facet: Malaysia + Singapore only
    assert bodies[1]["appliedFacets"] == {
        "Location_Country": ["80938777cac5440fab50d729f9634969", "972dc4ba8d454bc0b893ff84b1529077"]
    }
    # "Supply Planner 3" isn't a tech title, so its ad is never fetched
    assert detail.call_count == 2 and len(out) == 2
    j = out[0]
    assert j.company == "Hp" and j.title == "MEMS Wafer Fab G5 KKM Process Engineer"
    assert j.location == "Singapore, South West, Singapore" and j.employment_type == "Full time"
    assert j.posted_at is not None and j.posted_at.date().isoformat() == "2026-12-03"
    assert j.external_id == "hp:3169917-2" and j.url.startswith("https://hp.wd5.myworkdayjobs.com/")
    assert len(j.description) > 200
    named = WorkdaySource(
        boards=["hp/wd5/ExternalCareerSite"],
        names={"hp/wd5/ExternalCareerSite": "HP"},
        client=fast(),
    )
    assert named.company_name("hp/wd5/ExternalCareerSite") == "HP"
    assert src.count("hp/wd5/ExternalCareerSite") == 103  # SG 65 + MY 38, from one request


def test_workday_posted_text() -> None:
    from datetime import date

    from jobradar_sources_ats.workday import _posted

    today = date(2026, 12, 5)
    assert _posted("Posted Today", today).date() == today  # type: ignore[union-attr]
    assert _posted("Posted Yesterday", today).date().day == 4  # type: ignore[union-attr]
    assert _posted("Posted 30+ Days Ago", today).date().isoformat() == "2026-11-05"  # type: ignore[union-attr]
    assert _posted("", today) is None


SF = "https://careers.alliancebank.com.my"


@respx.mock
def test_successfactors_sitemap_and_job_page() -> None:
    respx.get(f"{SF}/sitemap.xml").respond(
        text=(FX / "successfactors_sitemap.xml").read_text(encoding="utf-8")
    )
    page = respx.get(url__startswith=f"{SF}/job/").respond(
        text=(FX / "successfactors_job.html").read_text(encoding="utf-8")
    )
    src = SuccessFactorsSource(boards=["careers.alliancebank.com.my"], client=fast())
    out = check_job_source(src)
    # the sales job is skipped from its URL alone; the About Us page isn't a job
    assert page.call_count == 1 and len(out) == 1
    j = out[0]
    assert j.title == "Senior Executive, Provision & Impairment Analytics"
    assert j.location == "Kuala Lumpur, MY, 50450" and j.company == "Alliancebank"
    assert "&amp;" not in j.url and j.external_id == "careers.alliancebank.com.my:50937944"
    assert j.posted_at is not None and j.posted_at.date().isoformat() == "2026-11-21"
    assert "Job Responsibilities" in j.description
    assert src.count("https://careers.alliancebank.com.my/") == 2


def test_successfactors_country_check() -> None:
    src = SuccessFactorsSource(boards=["x.example.com"], client=fast())
    assert src._country_ok("Kuala Lumpur, MY, 50450") and src._country_ok("Singapore, SG")
    assert not src._country_ok("Jakarta, ID") and not src._country_ok("London, England")
    assert src._country_ok("")  # no location: keep


@respx.mock
def test_workday_lists_jobs_even_when_ads_are_rate_limited() -> None:
    respx.post(f"{WD}/jobs").respond(json=load("workday_hp_list.json"))
    respx.get(url__startswith=f"{WD}/job/").respond(429)
    client = PoliteClient(min_interval=0, retries=0)
    src = WorkdaySource(boards=["hp/wd5/ExternalCareerSite"], client=client)
    out = list(src.search(None))  # type: ignore[arg-type]
    assert [j.title for j in out] == [
        "MEMS Wafer Fab G5 KKM Process Engineer",
        "Product Technical Marketing Engineer",
    ]
    assert out[0].description == "" and out[0].payload["ad"] is False
    assert out[0].location == "Singapore, South West, Singapore" and out[0].posted_at is not None
    assert "rate-limited" in src.board_errors["hp/wd5/ExternalCareerSite"]
