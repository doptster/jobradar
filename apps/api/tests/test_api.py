from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from jobradar_core.models import Country, Job
from jobradar_storage import JobRepo, make_engine, make_session_factory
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
        JobRepo(s).upsert(Job(title="Staff Engineer", company="Acme", url="u", country=Country.SG))
        s.commit()
    from jobradar_api.main import app

    return TestClient(app)


def test_health(client: TestClient) -> None:
    assert client.get("/health").json()["status"] == "ok"


def test_jobs_list_and_get(client: TestClient) -> None:
    page = client.get("/jobs", params={"country": "SG"}).json()
    assert page["total"] == 1
    fp = page["items"][0]["fingerprint"]
    assert client.get(f"/jobs/{fp}").json()["title"] == "Staff Engineer"
    assert client.get("/jobs/missing").status_code == 404


def test_modules_endpoint(client: TestClient) -> None:
    body = client.get("/modules").json()
    assert body["fit_scorer"]["active"] == "rule"
