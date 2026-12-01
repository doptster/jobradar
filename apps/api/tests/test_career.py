import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from jobradar_core.models import Country, Job, Level
from jobradar_fit_score import RuleScorer
from jobradar_storage import JobRepo, make_engine, make_session_factory
from jobradar_storage.migrate import upgrade

ROOT = Path(__file__).parents[3]
LINES = [
    "Alex Tan",
    "Lead Software Engineer",
    "EXPERIENCE",
    "Lead Engineer at Fintech Co  Jan 2016 - Present",
    "- Led a team of 6 engineers building payment services in Kotlin and Kafka",
    "- Architected the order platform used across teams",
    "- Mentored engineers and ran system design reviews",
    "SKILLS",
    "Kotlin, Kafka, AWS",
]


def pdf() -> bytes:
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    y = 800
    for ln in LINES:
        c.drawString(40, y, ln)
        y -= 18
    c.save()
    return buf.getvalue()


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[TestClient, str]:
    url = f"sqlite:///{tmp_path}/c.db"
    monkeypatch.setenv("JOBRADAR_DB", url)
    monkeypatch.setenv("JOBRADAR_CONFIG", str(ROOT / "config" / "config.example.yaml"))
    from jobradar_api import deps

    deps.get_config.cache_clear()
    deps._factory.cache_clear()
    upgrade()
    job = Job(
        title="Staff Engineer",
        company="Acme",
        url="u",
        country=Country.SG,
        level=Level.STAFF,
        skills=["kotlin", "kafka", "golang"],
        description="We need 8+ years of experience building distributed systems.",
    )
    with make_session_factory(make_engine(url))() as s:
        JobRepo(s).upsert(job)
        s.commit()
    from jobradar_api.main import app

    return TestClient(app), job.fingerprint


def test_onboarding_titles_and_rescore_on_upload(client: tuple[TestClient, str]) -> None:
    c, fp = client
    assert c.get("/onboarding").json() == {"has_resume": False, "has_preferences": False}
    assert c.get("/career/titles").status_code == 404
    assert (
        c.post(
            "/resume?structure=false", files={"file": ("cv.pdf", pdf(), "application/pdf")}
        ).status_code
        == 201
    )
    assert c.get("/onboarding").json()["has_resume"] is True
    titles = c.get("/career/titles").json()
    assert titles[0]["title"] in {"Staff Engineer", "Lead Engineer"} and titles[0]["score"] >= 60
    staff = next(t for t in titles if t["level"] == "staff")
    assert staff["open_jobs"] == 1 and any("“" in r for r in staff["reasons"])
    # upload triggered a rescore with the resume: per-job matched/gaps are populated
    job = c.get(f"/jobs/{fp}").json()
    assert job["fit"]["impl"] == f"rule@{RuleScorer.version}"
    assert set(job["fit"]["matched"]) >= {"kotlin", "kafka"} and "golang" in job["fit"]["gaps"]
    # ...and is blended with the resume-vs-JD role match
    role = job["fit"]["role"]
    assert role and {"responsibilities", "nature", "domain", "wording"} <= set(
        job["fit"]["components"]
    )
    assert role["impl"].startswith("role@") and 0 <= role["score"] <= 1


def test_deep_compare_needs_llm_then_works(client: tuple[TestClient, str]) -> None:
    import json

    from jobradar_api import deps
    from jobradar_api.main import app
    from jobradar_llm.fake import FakeProvider

    c, fp = client
    c.post("/resume?structure=false", files={"file": ("cv.pdf", pdf(), "application/pdf")})
    app.dependency_overrides[deps.get_llm] = lambda: None
    assert c.post(f"/jobs/{fp}/deep-compare").status_code == 503
    reply = json.dumps({"summary": "s", "overall": "good", "requirements": []})
    app.dependency_overrides[deps.get_llm] = lambda: FakeProvider(responses={"Compare": reply})
    assert c.post(f"/jobs/{fp}/deep-compare").json()["overall"] == "good"
    assert c.get(f"/jobs/{fp}/deep-compare").json()["summary"] == "s"
    app.dependency_overrides.clear()
