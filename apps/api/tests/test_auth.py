import base64

import pytest
from fastapi.testclient import TestClient
from jobradar_api.main import app


@pytest.fixture()
def client() -> TestClient:
    return TestClient(app)


def _basic(pw: str, user: str = "me") -> dict[str, str]:
    return {"Authorization": "Basic " + base64.b64encode(f"{user}:{pw}".encode()).decode()}


def test_open_without_password(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("JOBRADAR_PASSWORD", raising=False)
    assert client.get("/no-such-page").status_code == 404  # reached the router


def test_password_required_when_set(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JOBRADAR_PASSWORD", "s3cret pass")
    r = client.get("/no-such-page")
    assert r.status_code == 401
    assert r.headers["www-authenticate"].startswith("Basic")
    assert client.get("/no-such-page", headers={"X-JobRadar-Key": "wrong"}).status_code == 401
    assert client.get("/no-such-page", headers=_basic("wrong")).status_code == 401
    assert client.get("/no-such-page", headers={"Authorization": "Basic !!!"}).status_code == 401
    assert client.get("/no-such-page", headers={"X-JobRadar-Key": "s3cret pass"}).status_code == 404
    assert client.get("/no-such-page", headers=_basic("s3cret pass")).status_code == 404
    assert client.get("/no-such-page", headers=_basic("s3cret pass", user="")).status_code == 404


def test_health_stays_open(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JOBRADAR_PASSWORD", "x")
    assert client.get("/health").status_code == 200


def test_non_ascii_password(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JOBRADAR_PASSWORD", "pä ss🔑")
    ok = {"X-JobRadar-Key": "p%C3%A4%20ss%F0%9F%94%91"}  # what the web app sends
    assert client.get("/no-such-page", headers=ok).status_code == 404
    utf8 = {b"X-JobRadar-Key": "pä ss🔑".encode()}  # raw UTF-8 bytes, as curl sends
    assert client.get("/no-such-page", headers=utf8).status_code == 404
    assert client.get("/no-such-page", headers=_basic("pä ss🔑")).status_code == 404
    assert client.get("/no-such-page", headers={"X-JobRadar-Key": "p%C3%A4"}).status_code == 401
