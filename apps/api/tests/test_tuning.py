"""Tuning: specialties hide / down-rank jobs, keywords hide / boost, preview writes nothing."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from jobradar_core.models import Country, Job, Level
from jobradar_storage import DocumentRepo, JobRepo, make_engine, make_session_factory
from jobradar_storage.migrate import upgrade

ROOT = Path(__file__).parents[3]
RESUME = """Alex Tan
Lead Software Engineer
Lead Engineer at Fintech Co  Jan 2016 - Present
- Built backend microservices and REST APIs on Kafka and PostgreSQL
- Designed distributed systems for payments
"""
SDET = Job(
    title="Senior / Lead Software Development Engineer in Test",
    company="Acme",
    url="u1",
    country=Country.SG,
    level=Level.LEAD,
    description="Lead test automation frameworks and regression test suites. Python, CI/CD.",
)
BACKEND = Job(
    title="Lead Backend Engineer",
    company="PayCo",
    url="u2",
    country=Country.SG,
    level=Level.LEAD,
    description="Build microservices and REST APIs on Kafka for our GraphQL gateway.",
)


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    url = f"sqlite:///{tmp_path}/t.db"
    monkeypatch.setenv("JOBRADAR_DB", url)
    monkeypatch.setenv("JOBRADAR_CONFIG", str(ROOT / "config" / "config.example.yaml"))
    from jobradar_api import deps

    deps.get_config.cache_clear()
    deps._factory.cache_clear()
    upgrade()
    with make_session_factory(make_engine(url))() as s:
        JobRepo(s).upsert(SDET)
        JobRepo(s).upsert(BACKEND)
        DocumentRepo(s).save("resume", {"text": RESUME}, impl="test")
        s.commit()
    from jobradar_api.main import app

    return TestClient(app)


def _prefs(c: TestClient) -> dict:
    return c.get("/preferences").json()["preferences"]


def test_defaults_from_resume_then_hide_ok_and_boost(client: TestClient) -> None:
    c = client
    c.put("/preferences", json=_prefs(c))  # save + rescore
    t = c.get("/tuning").json()
    sp = {x["key"]: x for x in t["specialties"]}
    assert sp["backend"]["yours"] and sp["backend"]["choice"] == "want"
    assert sp["qa_test"]["choice"] == "ok" and sp["qa_test"]["jobs"] == 1
    assert sp["devops_sre"]["choice"] == "want"  # adjacent to backend
    jobs = {j["title"]: j for j in c.get("/jobs").json()["items"]}
    sdet = jobs[SDET.title]["fit"]
    assert sdet["specialty"] == "qa_test" and any(
        "Outside your specialties" in r for r in sdet["reasons"]
    )

    # preview: hide QA, boost graphql. Nothing is written.
    draft = {
        "tuning": {
            **t["tuning"],
            "specialties": {"qa_test": "hide"},
            "boost_keywords": ["GraphQL"],
        },
        "exclude_keywords": [],
    }
    pv = c.post("/tuning/preview", json=draft).json()
    assert pv["hidden"] == 1 and pv["newly_hidden"] == [SDET.title] and pv["boosted"] == 1
    assert [r["title"] for r in pv["top"]] == [BACKEND.title]
    assert pv["top"][0]["after"] > pv["top"][0]["before"]
    assert c.get("/jobs").json()["hidden"] == 0  # still unchanged

    # save it: hidden from the list and counted
    p = _prefs(c)
    p["tuning"] = draft["tuning"]
    c.put("/preferences", json=p)
    page = c.get("/jobs").json()
    assert [j["title"] for j in page["items"]] == [BACKEND.title] and page["hidden"] == 1
    assert len(c.get("/jobs?show_hidden=true").json()["items"]) == 2
    assert c.get("/tuning").json()["specialties"][4]["choice"] == "hide"


def test_title_keyword_hides(client: TestClient) -> None:
    c = client
    p = _prefs(c)
    p["search"]["exclude_keywords"] = ["backend"]
    c.put("/preferences", json=p)
    page = c.get("/jobs").json()
    assert [j["title"] for j in page["items"]] == [SDET.title] and page["hidden"] == 1
