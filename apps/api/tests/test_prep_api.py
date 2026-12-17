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


def test_mock_interview_graded_by_claude_needs_no_key(client: tuple[TestClient, str]) -> None:
    """Claude Desktop (through the MCP server) asks and grades; JobRadar keeps the result
    with the same checks as its own grading."""
    from jobradar_api import deps
    from jobradar_api.main import app

    c, fp = client
    app.dependency_overrides[deps.get_llm] = lambda: None  # no LLM key, as for the owner
    app_id = c.post("/applications", json={"job_fingerprint": fp, "status": "interviewing"}).json()[
        "id"
    ]
    assert c.post(f"/prep/mock/{app_id}").status_code == 503  # JobRadar would need a key
    m = c.post(f"/prep/mock/{app_id}", params={"grader": "claude"}).json()
    assert len(m["questions"]) == 5

    rub = c.get("/prep/rubric").json()
    assert set(rub["rubric"]) == {"structure", "specifics", "proves", "level", "depth"}
    assert rub["weak_score"] == 2 and "180 words" in rub["stronger_answer"]
    assert rub["follow_ups"] == 2 and rub["probes"]["system_design"]

    def grade(**kw: object) -> object:
        body = {"index": 0, "answer": "I led the payments migration.", "score": 3} | kw
        return c.post(f"/prep/mock/{app_id}/grade", json=body)

    assert grade(index=9).status_code == 404
    assert grade(answer="  ").status_code == 422
    assert grade(score=7).status_code == 422
    g = grade(
        score=2,
        worked=["Named the project", "", "a", "b", "c"],
        missing=["The result"],
        stronger="I led the payments migration. [add: the outcome, e.g. a number]",
    ).json()
    assert (
        g["score"] == 2 and g["by"] == "claude" and g["worked"] == ["Named the project", "a", "b"]
    )
    assert g["stronger"].startswith("I led") and g["note"] is None
    # a rewrite that invents a number is dropped, with the reason
    g = grade(index=1, score=3, stronger="I led the migration and cut costs by 37%.").json()
    assert g["stronger"] is None and "37" in g["note"]
    # follow-up answers count as the user's own words
    ups = [{"question": "How much?", "answer": "costs fell by 37%"}]
    g = grade(index=2, score=4, stronger="Costs fell by 37%.", follow_ups=ups).json()
    assert g["stronger"] and g["follow_ups"] == ups
    saved = c.get(f"/prep/mock/{app_id}").json()
    assert saved["grades"]["0"]["by"] == "claude" and saved["grades"]["1"]["score"] == 3
    assert c.get("/prep/routine").json()["focus"] == [m["questions"][0]["category"]]


def test_about_the_company(client, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    c = client[0] if isinstance(client, tuple) else client
    job = c.get("/jobs").json()["items"][0]
    fp, company = job["fingerprint"], job["company"]
    a = c.get("/prep/about", params={"company": company, "fp": fp}).json()
    assert a["about"] is None and a["can_search"] is False and a["recruiter"] is False
    assert a["known"]["open_jobs"] >= 1 and a["known"]["applications"] == 0
    assert c.get("/prep/about", params={"company": "Nobody Ltd"}).json()["known"] is None
    assert c.post("/prep/about", params={"company": company}).status_code == 503

    from jobradar_api.routers.prep import company as r
    from jobradar_prep import About

    calls: list[str] = []

    def fake(company: str, client: object, model: str, country: str | None = None) -> About:
        calls.append(company)
        return About(company=company, found=True, summary="Payments.", facts=["HQ: Singapore"])

    monkeypatch.setattr(r, "search_client", lambda cfg: object())
    monkeypatch.setattr(r, "about_company", fake)
    out = c.post("/prep/about", params={"company": company, "country": "SG", "fp": fp}).json()
    assert out["about"]["facts"] == ["HQ: Singapore"] and out["at"]
    # saved once per company: any job there shows it
    again = c.get("/prep/about", params={"company": company}).json()
    assert again["about"]["summary"] == "Payments." and calls == [company]

    # a recruiter post for an unnamed client has nothing to look up
    m = c.post(
        "/jobs/manual",
        json={
            "title": "Head of Engineering",
            "company": "",
            "location": "Kuala Lumpur",
            "description": "Our client, an award-winning InsurTech, is hiring a Head of Engineering.",
        },
    ).json()
    rec = c.get("/prep/about", params={"company": "x", "fp": m["fingerprint"]}).json()
    assert rec["recruiter"] is True
    assert c.post("/prep/about", params={"company": "x", "fp": m["fingerprint"]}).status_code == 422


def test_resume_focused_mock_and_design_round(client: tuple[TestClient, str]) -> None:
    from jobradar_api import deps
    from jobradar_api.main import app

    c, fp = client
    app.dependency_overrides[deps.get_llm] = lambda: None
    app_id = c.post("/applications", json={"job_fingerprint": fp, "status": "interviewing"}).json()[
        "id"
    ]
    m = c.post(f"/prep/mock/{app_id}", params={"grader": "claude", "focus": "resume"}).json()
    assert m["focus"] == "resume" and len(m["questions"]) == 5

    assert c.get(f"/prep/design/{app_id}").status_code == 404
    assert c.post(f"/prep/design/{app_id}", params={"task": "nope"}).status_code == 422
    d = c.post(f"/prep/design/{app_id}", params={"task": "dispatch"}).json()
    assert d["round"]["title"] == "Real-time dispatch" and d["summary"]["graded"] == 0
    assert "drives" in d["rubric"] and "payments_wallet" in d["tasks"]

    def grade(**kw: object) -> object:
        body = {"index": 0, "answer": "Riders and drivers in one city.", "score": 3} | kw
        return c.post(f"/prep/design/{app_id}/grade", json=body)

    assert grade(index=99).status_code == 404
    assert grade(answer=" ").status_code == 422
    assert grade(score=0).status_code == 422
    out = grade(follow_ups=[{"question": "Peak?", "answer": "Friday night"}]).json()
    g = out["round"]["grades"]["0"]
    assert g["score"] == 3 and g["minutes"] is not None and g["follow_ups"][0]["answer"]
    assert c.get(f"/prep/design/{app_id}").json()["summary"]["graded"] == 1


def test_coding_round(client: tuple[TestClient, str]) -> None:
    c, fp = client
    app_id = c.post("/applications", json={"job_fingerprint": fp, "status": "interviewing"}).json()[
        "id"
    ]
    assert c.get(f"/prep/coding/{app_id}").status_code == 404
    r = c.post(f"/prep/coding/{app_id}").json()
    assert len(r["problems"]) == 2 and r["problems"][0]["tests"]
    first = {p["id"] for p in r["problems"]}
    assert "correctness" in c.get("/prep/coding/rubric").json()["rubric"]

    def grade(**kw: object) -> object:
        return c.post(f"/prep/coding/{app_id}/grade", json={"index": 0, "score": 3} | kw)

    assert grade().status_code == 409  # nothing to grade yet
    att = {"index": 0, "code": "function f() {}", "passed": 2, "minutes": 14}
    assert c.post(f"/prep/coding/{app_id}/attempt", json=att | {"index": 5}).status_code == 404
    assert c.post(f"/prep/coding/{app_id}/attempt", json=att | {"code": " "}).status_code == 422
    r = c.post(f"/prep/coding/{app_id}/attempt", json=att).json()
    assert r["attempts"]["0"]["passed"] == 2 and r["attempts"]["0"]["minutes"] == 14
    assert grade(score=9).status_code == 422
    ups = [{"question": "Complexity?", "answer": "O(n)"}]
    r = grade(score=4, worked=["clean"], follow_ups=ups).json()
    assert r["grades"]["0"]["score"] == 4 and r["grades"]["0"]["follow_ups"] == ups
    # a new attempt clears the old grade
    r = c.post(f"/prep/coding/{app_id}/attempt", json=att).json()
    assert r["grades"] == {}
    again = c.post(f"/prep/coding/{app_id}").json()  # a new round tries new problems
    assert {p["id"] for p in again["problems"]} != first
