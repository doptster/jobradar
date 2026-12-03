import io
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from jobradar_core.models import Country, Job
from jobradar_llm.fake import FakeProvider
from jobradar_storage import JobRepo, make_engine, make_session_factory
from jobradar_storage.migrate import upgrade

ROOT = Path(__file__).parents[3]


def pdf() -> bytes:
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    y = 800
    for line in [
        "Sam Lee",
        "Lead Engineer",
        "sam@example.com",
        "SKILLS",
        "Kotlin, AWS, Kafka",
        "EXPERIENCE",
        "Lead Engineer at PayCo 2020 - Present",
        "- Built payment APIs in Kotlin on AWS",
    ]:
        c.drawString(50, y, line)
        y -= 18
    c.save()
    return buf.getvalue()


@pytest.fixture()
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[TestClient, str, FakeProvider]:
    url = f"sqlite:///{tmp_path}/d.db"
    monkeypatch.setenv("JOBRADAR_DB", url)
    monkeypatch.setenv("JOBRADAR_CONFIG", str(ROOT / "config" / "config.example.yaml"))
    from jobradar_api import deps

    deps.get_config.cache_clear()
    deps._factory.cache_clear()
    upgrade()
    job = Job(
        title="Staff Engineer",
        company="Acme",
        url="https://acme.example/jobs/1",
        country=Country.SG,
        skills=["kotlin", "kafka", "golang"],
        description="Payments",
    )
    with make_session_factory(make_engine(url))() as s:
        JobRepo(s).upsert(job)
        s.commit()
    llm = FakeProvider(
        responses={
            "Suggest edits": json.dumps(
                {
                    "suggestions": [
                        {
                            "section": "experience[0].bullets[0]",
                            "original": "Built payment APIs in Kotlin on AWS",
                            "suggested": "Built payment APIs in Kotlin on AWS, event-driven with Kafka",
                            "reason": "Kafka is in the JD and your skills",
                        }
                    ]
                }
            ),
            "cover letter": "Dear Acme team...",
        }
    )
    from jobradar_api.main import app

    app.dependency_overrides[deps.get_llm] = lambda: llm
    yield TestClient(app), job.fingerprint, llm
    app.dependency_overrides.clear()


def test_upload_tailor_accept_render_and_pack(setup: tuple[TestClient, str, FakeProvider]) -> None:
    client, fp, _ = setup
    assert client.get("/resume").status_code == 404
    bad = client.post("/resume", files={"file": ("x.pdf", b"nope", "application/pdf")})
    assert bad.status_code == 400
    r = client.post("/resume?structure=false", files={"file": ("cv.pdf", pdf(), "application/pdf")})
    assert r.status_code == 201 and r.json()["name"] == "Sam Lee"

    t = client.post(f"/jobs/{fp}/tailor").json()
    assert t["keywords_missing"] == ["golang"] and len(t["suggestions"]) == 1
    assert t["suggestions"][0]["new_claims"] == []
    assert client.get(f"/jobs/{fp}/tailor").json() == t

    tailored = client.post(f"/jobs/{fp}/tailor/accept", json={"accepted": [0]}).json()
    assert "event-driven" in tailored["experience"][0]["bullets"][0]
    html = client.get(f"/jobs/{fp}/resume.html").text
    assert "event-driven" in html and "Staff Engineer, Acme" in html

    pack = client.post(f"/jobs/{fp}/apply-pack").json()
    assert pack["cover_letter"].startswith("Dear Acme") and pack["apply_url"].startswith("https://")
    assert client.get("/llm/status").json()["configured"] is True


def test_profile_uses_resume_skills(setup: tuple[TestClient, str, FakeProvider]) -> None:
    client, _, _ = setup
    client.post("/resume?structure=false", files={"file": ("cv.pdf", pdf(), "application/pdf")})
    from jobradar_api import deps
    from jobradar_orchestrator import build_profile
    from jobradar_skill_extractor import KeywordSkillExtractor
    from jobradar_storage import DocumentRepo

    with deps.session_factory()() as s:
        prof = build_profile(
            deps.get_config(), DocumentRepo(s).latest("resume"), KeywordSkillExtractor()
        )
    assert {"kotlin", "aws", "kafka"} <= set(prof.skills)


def test_outreach_draft_and_log_as_sent(setup: tuple[TestClient, str, FakeProvider]) -> None:
    client, fp, llm = setup
    assert client.post(f"/jobs/{fp}/outreach", json={"kind": "referral"}).status_code == 404
    client.post("/resume?structure=false", files={"file": ("cv.pdf", pdf(), "application/pdf")})
    assert next(k["kind"] for k in client.get("/outreach/kinds").json()) == "referral"
    llm.responses["Write a"] = json.dumps(
        {"subject": "Referral at Acme?", "body": "Hi Mei, I built payment APIs in Rust."}
    )
    d = client.post(f"/jobs/{fp}/outreach", json={"kind": "referral", "contact": "Mei"}).json()
    assert d["source"] == "llm" and "Rust" in d["warnings"]  # not in the resume: flagged
    # without a key: the template
    from jobradar_api import deps
    from jobradar_api.main import app

    app.dependency_overrides[deps.get_llm] = lambda: None
    t = client.post(f"/jobs/{fp}/outreach", json={"kind": "follow_up"}).json()
    assert t["source"] == "template" and "Staff Engineer" in t["subject"]
    assert t["body"].rstrip().endswith("Sam Lee")
    # you sent it yourself: logged on a (new) tracker card with a follow-up date
    r = client.post(
        f"/jobs/{fp}/outreach/sent",
        json={"kind": "follow_up", "subject": t["subject"], "body": t["body"]},
    )
    assert r.status_code == 201
    a = client.get(f"/applications/{r.json()['application_id']}").json()
    assert a["status"] == "saved" and a["follow_up_on"] == r.json()["follow_up_on"]
    assert a["log"][-1]["kind"] == "email" and a["log"][-1]["text"].startswith(
        "Follow up after applying sent"
    )
    again = client.post(
        f"/jobs/{fp}/outreach/sent", json={"kind": "thank_you", "subject": "x", "body": "y"}
    )
    assert again.json()["application_id"] == r.json()["application_id"]  # same card
