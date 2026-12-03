import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from jobradar_core.models import Country, Job, Level, Track
from jobradar_llm.fake import FakeProvider
from jobradar_storage import JobRepo, make_engine, make_session_factory
from jobradar_storage.migrate import upgrade

ROOT = Path(__file__).parents[3]


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[TestClient, str]:
    url = f"sqlite:///{tmp_path}/prep.db"
    monkeypatch.setenv("JOBRADAR_DB", url)
    monkeypatch.setenv("JOBRADAR_CONFIG", str(ROOT / "config" / "config.example.yaml"))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    from jobradar_api import deps

    deps.get_config.cache_clear()
    deps._factory.cache_clear()
    upgrade()
    job = Job(
        title="Staff Engineer",
        company="Acme Pay",
        url="u",
        country=Country.MY,
        level=Level.STAFF,
        track=Track.IC,
        skills=["kafka", "aws"],
        description="Payments",
    )
    with make_session_factory(make_engine(url))() as s:
        JobRepo(s).upsert(job)
        s.commit()
    from jobradar_api.main import app

    llm = FakeProvider(
        responses={
            "likely interview questions": json.dumps(
                {
                    "items": [
                        {
                            "category": "system_design",
                            "question": "Design a ledger",
                            "why_asked": "payments",
                            "model_answer": "- double entry",
                        }
                    ]
                }
            )
        }
    )
    app.dependency_overrides[deps.get_llm] = lambda: llm
    yield TestClient(app), job.fingerprint
    app.dependency_overrides.clear()


def test_interviewing_creates_plan_and_progress(client: tuple[TestClient, str]) -> None:
    c, fp = client
    a = c.post("/applications", json={"job_fingerprint": fp, "status": "applied"}).json()
    assert c.get(f"/prep/plan/{a['id']}").status_code == 404
    c.post(f"/applications/{a['id']}/transition", json={"to": "interviewing"})
    plan = c.get(f"/prep/plan/{a['id']}").json()
    assert plan["band"] == "ic_staff" and len(plan["sessions"]) > 10
    ov = c.get("/prep/overview").json()
    assert ov[0]["has_plan"] and ov[0]["done"] == 0
    p2 = c.post(f"/prep/plan/{a['id']}/sessions/0", json={"done": True, "rating": 2}).json()
    assert p2["sessions"][0]["done"] is True
    assert c.get("/prep/overview").json()[0]["done"] == 1
    ics = c.get(f"/prep/plan/{a['id']}/ics")
    assert ics.headers["content-type"].startswith("text/calendar") and "BEGIN:VEVENT" in ics.text
    newer = c.post(f"/prep/plan/{a['id']}", json={"interview_date": "2026-12-08"}).json()
    assert newer["interview_date"] == "2026-12-08"


def test_routine_bank_questions_dossier(client: tuple[TestClient, str]) -> None:
    c, fp = client
    r = c.get("/prep/routine").json()
    assert len(r["sessions"]) == 3
    item = r["sessions"][0]["item_id"]
    assert c.post("/prep/routine/done", json={"item_id": item, "rating": 3}).status_code == 200
    assert item not in {x["item_id"] for x in c.get("/prep/routine").json()["sessions"]}
    r2 = c.put(
        "/prep/routine", json=[{"weekday": 1, "category": "leadership", "minutes": 30}]
    ).json()
    assert [x["category"] for x in r2["sessions"]] == ["leadership"]
    assert all(
        i["category"] == "dsa" for i in c.get("/prep/bank", params={"category": "dsa"}).json()
    )
    a = c.post("/applications", json={"job_fingerprint": fp, "status": "interviewing"}).json()
    qs = c.post(f"/prep/questions/{a['id']}").json()
    assert (
        qs[0]["question"] == "Design a ledger" and c.get(f"/prep/questions/{a['id']}").json() == qs
    )
    d = c.post(f"/prep/dossier/{a['id']}").json()
    assert (
        d["grounded"] is False and c.get(f"/prep/dossier/{a['id']}").json()["company"] == "Acme Pay"
    )


def test_job_prep_brief_and_reviews_without_key(client) -> None:  # type: ignore[no-untyped-def]
    c = client[0] if isinstance(client, tuple) else client
    fp = c.get("/jobs").json()["items"][0]["fingerprint"]
    b = c.get(f"/prep/brief/{fp}").json()
    assert b["loop"] and set(b["mix"]) == {"dsa", "system_design", "behavioural", "leadership"}
    assert c.get("/prep/brief/nope").status_code == 404
    r = c.get("/prep/reviews", params={"company": "Acme"}).json()
    assert r["reviews"] is None and r["links"][0]["site"] == "Glassdoor"
    assert r["can_search"] is False
    assert c.post("/prep/reviews", params={"company": "Acme"}).status_code == 503


def test_mock_interview_round_trip(client: tuple[TestClient, str]) -> None:
    c, fp = client
    app_id = c.post("/applications", json={"job_fingerprint": fp, "status": "interviewing"}).json()[
        "id"
    ]
    assert c.get(f"/prep/mock/{app_id}").status_code == 404
    m = c.post(f"/prep/mock/{app_id}").json()
    assert len(m["questions"]) == 5 and m["grades"] == {}
    from jobradar_api import deps
    from jobradar_api.main import app

    llm = FakeProvider(
        responses={
            "Score the answer": json.dumps(
                {
                    "score": 2,
                    "worked": ["Honest"],
                    "missing": ["A result"],
                    "stronger": "I owned it. [add: the outcome]",
                }
            )
        }
    )
    app.dependency_overrides[deps.get_llm] = lambda: llm
    assert (
        c.post(f"/prep/mock/{app_id}/answer", json={"index": 0, "answer": " "}).status_code == 422
    )
    assert (
        c.post(f"/prep/mock/{app_id}/answer", json={"index": 9, "answer": "x"}).status_code == 404
    )
    g = c.post(
        f"/prep/mock/{app_id}/answer", json={"index": 0, "answer": "I owned the migration."}
    ).json()
    assert g["score"] == 2 and g["stronger"].startswith("I owned it")
    again = c.get(f"/prep/mock/{app_id}").json()
    assert again["grades"]["0"]["score"] == 2
    # a weak answer puts its category in this week's practice focus
    assert c.get("/prep/routine").json()["focus"] == [m["questions"][0]["category"]]
    app.dependency_overrides[deps.get_llm] = lambda: None
    assert c.post(f"/prep/mock/{app_id}").status_code == 503
