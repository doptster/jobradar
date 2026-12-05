from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from jobradar_core.models import Country, FitScore, Job, Level, SalaryRange
from jobradar_fit_score import RuleScorer
from jobradar_storage import FitScoreRepo, JobRepo, make_engine, make_session_factory
from jobradar_storage.migrate import upgrade

ROOT = Path(__file__).parents[3]


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    url = f"sqlite:///{tmp_path}/api.db"
    monkeypatch.setenv("JOBRADAR_DB", url)
    monkeypatch.setenv("JOBRADAR_CONFIG", str(ROOT / "config" / "config.example.yaml"))
    from jobradar_api import deps

    deps.get_config.cache_clear()
    deps._factory.cache_clear()
    upgrade()
    with make_session_factory(make_engine(url))() as s:
        for title, lvl, score in [
            ("Staff Engineer", Level.STAFF, 88.0),
            ("Lead Engineer", Level.LEAD, 60.0),
        ]:
            j = Job(
                title=title,
                company="Acme",
                url="u",
                country=Country.SG,
                level=lvl,
                salary=SalaryRange(currency="MYR", min=20000, max=30000),
            )
            JobRepo(s).upsert(j)
            FitScoreRepo(s).upsert(
                j.fingerprint, FitScore(score=score, impl=f"rule@{RuleScorer.version}")
            )
        s.commit()
    from jobradar_api.main import app

    return TestClient(app)


def test_health(client: TestClient) -> None:
    assert client.get("/health").json()["status"] == "ok"


def test_jobs_sorted_by_fit(client: TestClient) -> None:
    page = client.get("/jobs", params={"country": "SG"}).json()
    assert page["total"] == 2
    assert [j["fit"]["score"] for j in page["items"]] == [88.0, 60.0]
    assert client.get("/jobs", params={"min_fit": 70}).json()["total"] == 1
    fp = page["items"][0]["fingerprint"]
    assert client.get(f"/jobs/{fp}").json()["fit"]["score"] == 88.0
    assert client.get("/jobs/missing").status_code == 404


def test_tracker_flow(client: TestClient) -> None:
    fp = client.get("/jobs").json()["items"][0]["fingerprint"]
    a = client.post("/applications", json={"job_fingerprint": fp}).json()
    assert a["status"] == "saved" and "applied" in a["allowed"]
    assert client.post("/applications", json={"job_fingerprint": fp}).status_code == 409
    a = client.post(f"/applications/{a['id']}/transition", json={"to": "applied"}).json()
    assert a["status"] == "applied" and len(a["history"]) == 2
    bad = client.post(f"/applications/{a['id']}/transition", json={"to": "accepted"})
    assert bad.status_code == 409
    a = client.patch(f"/applications/{a['id']}", json={"notes": "referred by Sam"}).json()
    assert a["notes"] == "referred by Sam"
    board = client.get("/tracker/board").json()["columns"]
    applied = next(c for c in board if c["status"] == "applied")
    assert applied["items"][0]["job"]["fit"] == 88.0
    job = client.get(f"/jobs/{fp}").json()
    assert job["application_status"] == "applied"


def test_stats_and_modules(client: TestClient) -> None:
    st = client.get("/stats").json()
    assert st["active_jobs"] == 2 and st["by_country"] == {"SG": 2}
    assert client.get("/modules").json()["fit_scorer"]["active"] == "rule"


def test_analytics_endpoints(client: TestClient) -> None:
    m = client.get("/analytics/market").json()
    assert m["total_active"] == 2 and m["by_level"] == {"staff": 1, "lead": 1}
    fp = client.get("/jobs").json()["items"][0]["fingerprint"]
    client.post("/applications", json={"job_fingerprint": fp, "status": "applied"})
    p = client.get("/analytics/personal").json()
    assert p["funnel"]["applied"] == 1 and p["response_rate"] == 0.0
    rc = client.get(f"/analytics/response/{fp}").json()
    assert 0 < rc["probability"] < 1 and rc["model"].startswith("heuristic")


def test_top_picks_and_chance_sort(client: TestClient) -> None:
    picks = client.get("/jobs/top-picks").json()
    # fixture jobs have fit 88 (staff) and 60 (lead): only the 88 clears min_fit 80
    assert [p["job"]["title"] for p in picks] == ["Staff Engineer"] and "fit 88" in picks[0]["why"]
    assert client.get("/jobs", params={"sort": "chance"}).status_code == 200
    # Apply now follows the Jobs page filters, incl. a minimum typed in another currency
    assert client.get("/jobs/top-picks", params={"country": "MY"}).json() == []
    sgd = {"min_salary": 8000, "salary_currency": "SGD"}  # ≈ MYR 26k: 30k max clears it
    assert len(client.get("/jobs/top-picks", params=sgd).json()) == 1
    assert client.get("/jobs/top-picks", params={**sgd, "min_salary": 10000}).json() == []
    assert client.get("/jobs", params={**sgd, "min_salary": 10000}).json()["total"] == 0


def test_contacts_log_and_reminders(client: TestClient) -> None:
    fp = client.get("/jobs").json()["items"][0]["fingerprint"]
    a = client.post("/applications", json={"job_fingerprint": fp, "status": "applied"}).json()
    aid = a["id"]
    a = client.patch(
        f"/applications/{aid}/details",
        json={"contacts": [{"name": "Mei", "role": "Recruiter"}], "follow_up_on": "2026-12-01"},
    ).json()
    assert a["contacts"][0]["name"] == "Mei" and a["follow_up_on"] == "2026-12-01"
    r = client.post(
        f"/applications/{aid}/log",
        json={"kind": "interview", "text": "Panel with CTO", "on": "2026-12-04"},
    )
    assert r.status_code == 201 and r.json()["log"][0]["kind"] == "interview"
    assert (
        client.post(f"/applications/{aid}/log", json={"kind": "x", "text": "?"}).status_code == 422
    )
    assert client.get(f"/applications/{aid}").json()["contacts"][0]["role"] == "Recruiter"
    rem = client.get("/tracker/reminders", params={"today": "2026-12-03"}).json()
    assert [x["kind"] for x in rem] == ["interview", "follow_up_due"]
    assert "Acme" in rem[0]["text"]
    a = client.patch(f"/applications/{aid}/details", json={"clear_follow_up": True}).json()
    assert a["follow_up_on"] is None and a["contacts"]  # contacts untouched
    assert client.patch("/applications/nope/details", json={}).status_code == 404


def test_edit_and_delete_a_timeline_entry(client: TestClient) -> None:
    fp = client.get("/jobs").json()["items"][0]["fingerprint"]
    aid = client.post("/applications", json={"job_fingerprint": fp, "status": "applied"}).json()[
        "id"
    ]
    client.post(f"/applications/{aid}/log", json={"kind": "note", "text": "first"})
    log = client.post(
        f"/applications/{aid}/log", json={"kind": "call", "text": "Call with Mei: budget TBC"}
    ).json()["log"]
    at = log[1]["at"]
    r = client.put(
        f"/applications/{aid}/log/1",
        json={
            "kind": "interview",
            "text": "Call with Mei: budget SGD 20-24k",
            "on": "2026-12-08",
            "at": at,
        },
    )
    assert r.status_code == 200
    e = r.json()["log"][1]
    assert e["kind"] == "interview" and e["text"].endswith("20-24k") and e["on"] == "2026-12-08"
    assert e["at"] == at and e["edited_at"]  # keeps its place in the timeline
    assert r.json()["log"][0]["text"] == "first"  # the other entry is untouched
    # the edited date feeds reminders like any other entry
    rem = client.get("/tracker/reminders", params={"today": "2026-12-07"}).json()
    assert any(x["kind"] == "interview" for x in rem)
    # a stale view (wrong `at`) or a missing entry changes nothing
    first_at = log[0]["at"]
    stale = {"kind": "note", "text": "x", "at": first_at}
    assert client.put(f"/applications/{aid}/log/1", json=stale).status_code == 409
    assert client.put(f"/applications/{aid}/log/7", json=stale).status_code == 404
    assert client.put("/applications/nope/log/0", json=stale).status_code == 404
    d = client.delete(f"/applications/{aid}/log/0", params={"at": first_at})
    assert d.status_code == 200 and [x["kind"] for x in d.json()["log"]] == ["interview"]


def test_whats_new_summary(client: TestClient) -> None:
    first = client.get("/jobs").json()["items"]
    long_ago = "2020-01-01T00:00:00Z"
    w = client.get("/jobs/summary", params={"since": long_ago}).json()
    assert w["new_matches"] == 2 and w["new_strong"] == 1
    assert [p["job"]["title"] for p in w["new_picks"]] == ["Staff Engineer"]
    assert w["closed"] == [] and w["salaries"] == []
    assert client.get("/jobs", params={"new_since": long_ago}).json()["total"] == 2
    future = "2099-01-01T00:00:00"  # naive = UTC
    w = client.get("/jobs/summary", params={"since": future}).json()
    assert w["new_matches"] == 0 and w["new_picks"] == []
    assert client.get("/jobs", params={"new_since": future}).json()["total"] == 0
    assert first


def test_salary_data_points(client: TestClient) -> None:
    before = client.get("/salary/data").json()
    assert set(before["countries"]) == {"MY", "SG"} and before["countries"]["MY"]["needed"] > 0
    bad = client.post("/salary/points", json={"title": "Lead", "country": "MY", "currency": "MYR"})
    assert bad.status_code == 422  # no amount
    p = client.post(
        "/salary/points",
        json={
            "title": "Staff Engineer",
            "country": "MY",
            "min": 25000,
            "max": 20000,
            "currency": "myr",
            "note": "offer",
        },
    ).json()
    assert (p["min"], p["max"], p["currency"]) == (20000, 25000, "MYR")  # swapped and upper-cased
    assert [x["id"] for x in client.get("/salary/points").json()] == [p["id"]]
    assert client.get("/salary/data").json()["countries"]["MY"]["rows"] >= 1
    assert client.delete(f"/salary/points/{p['id']}").status_code == 204
    assert client.get("/salary/points").json() == []
    assert client.delete("/salary/points/nope").status_code == 404


def test_reestimate_runs_are_coalesced(monkeypatch: pytest.MonkeyPatch) -> None:
    import threading
    import time

    from jobradar_api.routers import salary

    runs: list[int] = []
    gate = threading.Event()

    def slow() -> None:
        runs.append(1)
        gate.wait(2)

    monkeypatch.setattr(salary, "_reestimate_once", slow)
    first = threading.Thread(target=salary._reestimate)
    first.start()
    time.sleep(0.05)
    for _ in range(5):  # five changes while the first run is busy
        salary._reestimate()
    gate.set()
    first.join(3)
    assert len(runs) == 2  # the first run, then one pass for everything that came in


def test_company_page(client: TestClient) -> None:
    c = client.get("/companies/Acme").json()
    assert c["name"] == "Acme" and len(c["jobs"]) == 2 and c["closed"] == 0
    assert [j["fit"]["score"] for j in c["jobs"]] == [88.0, 60.0]  # best fit first
    assert len(c["weekly"]) == 12 and c["recruiter_posts"] == []
    assert client.get("/companies/ACME%20Pte.%20Ltd.").json()["key"] == "acme"  # names work too
    assert client.get("/companies/nobody").status_code == 404


def test_discover_similar_companies_and_titles(client: TestClient) -> None:
    from jobradar_api import deps

    pay = "Build payment APIs and card processing.\nOwn the payments ledger and settlement."
    with deps.session_factory()() as s:
        for i, (t, c) in enumerate(
            [
                ("Platform Engineering Lead, Core", "PayOne"),
                ("Platform Engineering Lead (Hybrid)", "PayTwo"),
                ("Senior Engineer", "CardCo"),
            ]
        ):
            JobRepo(s).upsert(
                Job(title=t, company=c, url=f"x{i}", country=Country.SG, description=pay)
            )
        s.commit()
    items = client.get("/jobs", params={"limit": 50}).json()["items"]
    for j in items:
        if j["company"] in ("PayOne", "PayTwo"):
            client.post("/applications", json={"job_fingerprint": j["fingerprint"]})
    sim = client.get("/discover/companies").json()
    assert sim and sim[0]["name"] == "CardCo" and sim[0]["reasons"]
    titles = client.get("/discover/titles").json()
    assert [t["title"] for t in titles] == ["Platform Engineering Lead"]


def test_not_for_me_undo_and_suggestions(client: TestClient) -> None:
    fps = [j["fingerprint"] for j in client.get("/jobs").json()["items"]]
    s0 = client.get("/feedback").json()
    assert s0["reasons"]["onsite_only"] == "On-site only" and s0["learning"]["active"] is False
    assert s0["learning"]["needed"] == 30
    r = client.post(f"/jobs/{fps[0]}/feedback", json={"reason": "company"}).json()
    assert r["hidden"] == "Not for me: not this company"
    assert client.get("/jobs").json()["total"] == 1  # hidden from the list
    assert client.get(f"/jobs/{fps[0]}/feedback").json()["feedback"]["reason"] == "company"
    assert client.post(f"/jobs/{fps[0]}/feedback", json={"reason": "x"}).status_code == 422
    sug = client.get("/feedback").json()["suggestions"]
    assert sug[0]["id"] == "exclude_companies:company" and sug[0]["change"]["values"] == ["Acme"]
    after = client.post("/feedback/suggestions/apply", json={"id": sug[0]["id"]}).json()
    assert after["suggestions"] == []
    assert "Acme" in client.get("/preferences").json()["preferences"]["search"]["exclude_companies"]
    assert client.delete(f"/jobs/{fps[0]}/feedback").json()["hidden"] is None
    t = client.get("/tuning").json()
    assert {d["key"] for d in t["dealbreakers"]} >= {"contract", "onsite_only", "on_call"}


def test_ghost_flag_and_filter(client: TestClient) -> None:
    from datetime import timedelta

    from jobradar_api import deps
    from jobradar_core.models import utcnow

    with deps.session_factory()() as s:
        JobRepo(s).upsert(
            Job(
                title="Staff Engineer, Old",
                company="Stale Co",
                url="z",
                country=Country.SG,
                level=Level.STAFF,
                first_seen=utcnow() - timedelta(days=130),
                reposts=4,
            )
        )
        s.commit()
    only = client.get("/jobs", params={"ghost": "only"}).json()
    assert only["total"] == 1 and only["items"][0]["company"] == "Stale Co"
    g = only["items"][0]["ghost"]
    assert g["label"] == "May not be active" and "reposted 4\u00d7" in g["reasons"]
    assert client.get("/jobs", params={"ghost": "hide"}).json()["total"] == 2
    assert client.get("/jobs").json()["total"] == 3  # never hidden unless you ask
    fp = only["items"][0]["fingerprint"]
    assert client.get(f"/jobs/{fp}").json()["ghost"]["reasons"]
