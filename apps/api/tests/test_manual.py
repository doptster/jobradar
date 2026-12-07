"""Adding a job by hand: parse the pasted text, score it, and explain why the crawl missed it."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from jobradar_storage.migrate import upgrade

ROOT = Path(__file__).parents[3]
DM = (ROOT / "packages/orchestrator/tests/fixtures/recruiter_head_of_eng.txt").read_text(
    encoding="utf-8"
)


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("JOBRADAR_DB", f"sqlite:///{tmp_path}/m.db")
    monkeypatch.setenv("JOBRADAR_CONFIG", str(ROOT / "config" / "config.example.yaml"))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    from jobradar_api import deps

    deps.get_config.cache_clear()
    deps._factory.cache_clear()
    upgrade()
    from jobradar_api.main import app

    return TestClient(app)


def test_parse_add_and_diagnose_a_recruiter_dm(client: TestClient) -> None:
    c = client
    guess = c.post("/jobs/manual/parse", json={"text": DM}).json()
    assert guess["title"] == "Head of Engineering" and guess["country"] == "MY"
    body = {
        "title": guess["title"],
        "description": DM,
        "url": "https://www.linkedin.com/jobs/view/4495816841/",
        "location": guess["location"],
        "country": "MY",
    }
    r = c.post("/jobs/manual", json=body)
    assert r.status_code == 201, r.text
    out = r.json()
    codes = [x["code"] for x in out["diagnosis"]["reasons"]]
    assert codes[:2] == ["site", "recruiter"]
    # the example config's levels include head, so there's no level reason here
    job = c.get(f"/jobs/{out['fingerprint']}").json()
    assert job["level"] == "head" and job["fit"] is not None
    assert job["sources"][0].startswith("manual:")
    assert c.get(f"/jobs/{out['fingerprint']}/diagnosis").json()["reasons"][0]["code"] == "site"
    # it shows up in your list and in Coverage as "Added by you"
    titles = [j["title"] for j in c.get("/jobs?show_hidden=true&limit=200").json()["items"]]
    assert "Head of Engineering" in titles
    cov = c.get("/analytics/coverage").json()
    assert {s["source"]: s["label"] for s in cov["sources"]}["manual"] == "Added by you"


def test_manual_needs_title_and_description(client: TestClient) -> None:
    assert client.post("/jobs/manual", json={"title": "", "description": "x"}).status_code == 422


def test_salary_can_be_added_later_and_cleared(client: TestClient) -> None:
    c = client
    body = {
        "title": "Head of Engineering",
        "description": DM,
        "country": "MY",
        "url": "https://www.linkedin.com/jobs/view/4495816841/",
    }
    fp = c.post("/jobs/manual", json=body).json()["fingerprint"]
    before = c.get(f"/jobs/{fp}").json()
    assert before["salary"] is None and before["fit"]["components"]["salary"] == 0.5
    pay = {"salary_min": 18000, "salary_max": 22000, "salary_currency": "SGD"}
    r = c.patch(f"/jobs/{fp}/salary", json=pay)
    assert r.status_code == 200, r.text
    job = r.json()
    sal = job["salary"]
    assert sal["source"] == "listed" and sal["currency"] == "MYR" and sal["local_currency"] == "SGD"
    assert round(sal["local_max"]) == 22000 and sal["max"] > 60000  # ≈ MYR 72k
    assert (
        job["fit"]["components"]["salary"] == 1.0 and job["fit"]["score"] > before["fit"]["score"]
    )
    assert c.get(f"/jobs/{fp}").json()["salary"]["local_min"] == 18000  # stored
    cleared = c.patch(f"/jobs/{fp}/salary", json={}).json()
    assert cleared["salary"] is None
    assert c.patch(f"/jobs/{fp}/salary", json={"salary_min": 1}).status_code == 422  # no currency


def test_only_manual_jobs_salary_is_editable(client: TestClient) -> None:
    from jobradar_api import deps
    from jobradar_core.models import Country, Job
    from jobradar_storage import JobRepo, make_engine, make_session_factory

    j = Job(
        title="Staff Engineer",
        company="Acme",
        url="u",
        country=Country.SG,
        sources=["greenhouse:acme:1"],
    )
    with make_session_factory(make_engine(deps.get_config().storage.database_url))() as s:
        JobRepo(s).upsert(j)
        s.commit()
    pay = {"salary_min": 1, "salary_currency": "SGD"}
    assert client.patch(f"/jobs/{j.fingerprint}/salary", json=pay).status_code == 422
    assert client.patch("/jobs/nope/salary", json=pay).status_code == 404


def test_call_prep_for_the_dm_job_and_notes(client: TestClient) -> None:
    c = client
    body = {
        "title": "Head of Engineering",
        "description": DM,
        "country": "MY",
        "url": "https://www.linkedin.com/jobs/view/4495816841/",
    }
    fp = c.post("/jobs/manual", json=body).json()["fingerprint"]
    p = c.get(f"/prep/call/{fp}").json()
    ids = [q["id"] for q in p["questions"]]
    assert ids[0] == "client" and "budget" in ids and p["anchor"]["currency"] == "MYR"
    assert p["anchor"]["ask_low"] and "Don't go below MYR" in p["anchor"]["script"]
    assert (
        c.put(
            f"/prep/call/{fp}/notes", json={"text": "Client: Acme Insure. Budget SGD 20k."}
        ).status_code
        == 200
    )
    assert c.get(f"/prep/call/{fp}").json()["notes"].startswith("Client: Acme")
    assert c.get("/prep/call/nope").status_code == 404


def test_board_suggestions_after_adding_a_named_company(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from jobradar_orchestrator.manual import BoardHit

    monkeypatch.setattr(
        "jobradar_orchestrator.boards.find_board",
        lambda name: BoardHit(ats="ashby", board="nomadlabs", jobs=4) if "Nomad" in name else None,
    )
    monkeypatch.setattr("jobradar_orchestrator.manual.find_board", lambda name: None)
    body = {
        "title": "Staff Engineer",
        "company": "Nomad Labs",
        "description": "Build the platform. " * 10,
        "location": "Kuala Lumpur",
        "country": "MY",
    }
    assert client.post("/jobs/manual", json=body).status_code == 201
    sugg = client.get("/boards/suggestions").json()
    assert [(b["company"], b["ats"], b["board"]) for b in sugg] == [
        ("Nomad Labs", "ashby", "nomadlabs")
    ]
    assert client.post(f"/boards/suggestions/{sugg[0]['key']}/dismiss").status_code == 204
    assert client.get("/boards/suggestions").json() == []
    assert client.post("/boards/suggestions/nobody/dismiss").status_code == 404


def test_capture_fills_the_form_from_a_linkedin_page(client: TestClient) -> None:
    r = client.post(
        "/jobs/manual/capture",
        json={
            "page_title": "InsureCo hiring Head of Engineering in Kuala Lumpur, Malaysia | LinkedIn",
            "url": "https://www.linkedin.com/jobs/view/1/",
            "text": "Jobs\nMessaging\nAbout the job\n" + DM + "\nSet alert for similar jobs",
        },
    ).json()
    assert (r["title"], r["company"], r["country"]) == ("Head of Engineering", "InsureCo", "MY")
    assert r["description"].startswith("About the job") and "Messaging" not in r["description"]
