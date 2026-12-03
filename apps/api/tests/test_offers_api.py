from pathlib import Path

from fastapi.testclient import TestClient
from jobradar_storage.migrate import upgrade

ROOT = Path(__file__).parents[3]


def test_offers_round_trip(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("JOBRADAR_DB", f"sqlite:///{tmp_path}/o.db")
    monkeypatch.setenv("JOBRADAR_CONFIG", str(ROOT / "config" / "config.example.yaml"))
    from jobradar_api import deps

    deps.get_config.cache_clear()
    deps._factory.cache_clear()
    upgrade()
    from jobradar_api.main import app

    c = TestClient(app)
    assert c.get("/offers").json()["offers"] == []
    offers = [
        {"id": "a", "label": "KL", "country": "MY", "base_monthly": 20000},
        {"id": "b", "label": "SG", "country": "SG", "base_monthly": 13000, "on_ep": True},
    ]
    assert len(c.post("/offers/preview", json=offers).json()["rows"]) == 2
    assert c.get("/offers").json()["offers"] == []  # preview saves nothing
    out = c.put("/offers", json=offers).json()
    assert out["comparison"]["currency"] == "MYR"
    assert out["comparison"]["rows"][0]["result"]["tax"] == 41150
    assert [o["id"] for o in c.get("/offers").json()["offers"]] == ["a", "b"]
    assert c.put("/offers", json=[{**offers[0], "base_monthly": -1}]).status_code == 422


def test_applying_records_what_you_applied_with(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    url = f"sqlite:///{tmp_path}/w.db"
    monkeypatch.setenv("JOBRADAR_DB", url)
    monkeypatch.setenv("JOBRADAR_CONFIG", str(ROOT / "config" / "config.example.yaml"))
    from jobradar_api import deps
    from jobradar_core.models import Job
    from jobradar_storage import JobRepo, make_engine, make_session_factory

    deps.get_config.cache_clear()
    deps._factory.cache_clear()
    upgrade()
    jobs = [
        Job(title=f"Staff Engineer {i}", company="Acme", url=f"u{i}", sources=["lever:1"])
        for i in range(2)
    ]
    with make_session_factory(make_engine(url))() as s:
        for j in jobs:
            JobRepo(s).upsert(j)
        s.commit()
    from jobradar_api.main import app

    c = TestClient(app)
    a = c.post(
        "/applications", json={"job_fingerprint": jobs[0].fingerprint, "status": "saved"}
    ).json()
    c.post(f"/applications/{a['id']}/transition", json={"to": "applied"})
    c.post("/applications", json={"job_fingerprint": jobs[1].fingerprint, "status": "applied"})
    dims = {d["key"]: d for d in c.get("/analytics/personal").json()["what_gets_replies"]}
    assert dims["tailored"]["groups"] == [
        {
            "key": "Not tailored",
            "applied": 2,
            "replied": 0,
            "interviewed": 0,
            "reply_rate": 0.0,
            "interview_rate": 0.0,
        }
    ]
    assert dims["source"]["groups"][0]["key"] == "lever" and not dims["source"]["comparable"]
