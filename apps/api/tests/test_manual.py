"""Adding a job by hand: parse the pasted text, score it, and explain why the crawl missed it."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from jobradar_storage.migrate import upgrade

ROOT = Path(__file__).parents[3]
DM = (ROOT / "packages/orchestrator/tests/fixtures/recruiter_head_of_eng.txt").read_text()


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
