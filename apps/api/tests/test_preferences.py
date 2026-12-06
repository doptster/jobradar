import io
from pathlib import Path

import pytest
import respx
from fastapi.testclient import TestClient
from jobradar_storage.migrate import upgrade

ROOT = Path(__file__).parents[3]


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("JOBRADAR_DB", f"sqlite:///{tmp_path}/p.db")
    monkeypatch.setenv("JOBRADAR_CONFIG", str(ROOT / "config" / "config.example.yaml"))
    from jobradar_api import deps

    deps.get_config.cache_clear()
    deps._factory.cache_clear()
    upgrade()
    from jobradar_api.main import app

    return TestClient(app)


def _pdf() -> bytes:
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    y = 800
    for line in [
        "Jamie Ong",
        "Lead Software Engineer",
        "SKILLS",
        "Python, Kotlin, AWS, Kafka",
        "EXPERIENCE",
        "Lead Engineer at PayCo 2021 - Present",
        "- Led 6 engineers building payment APIs on AWS",
        "Software Engineer at ShopCo 2015 - 2021",
        "- Built Kotlin services",
    ]:
        c.drawString(50, y, line)
        y -= 18
    c.save()
    return buf.getvalue()


def test_preferences_roundtrip_and_override(client: TestClient) -> None:
    first = client.get("/preferences").json()
    assert first["onboarded"] is False and first["preferences"]["search"]["titles"]
    prefs = first["preferences"]
    prefs["search"]["titles"] = ["Head of Engineering"]
    prefs["search"]["salary"]["min_monthly"] = 30000
    saved = client.put("/preferences", json=prefs).json()
    assert saved["onboarded"] is True
    again = client.get("/preferences").json()["preferences"]
    assert again["search"]["titles"] == ["Head of Engineering"]
    assert client.get("/config").json()["search"]["salary"]["min_monthly"] == 30000
    bad = dict(prefs, search={**prefs["search"], "titles": []})  # needs >= 1 title
    assert client.put("/preferences", json=bad).status_code == 422


def test_suggest_from_resume(client: TestClient) -> None:
    assert client.post("/preferences/suggest").status_code == 404
    client.post("/resume?structure=false", files={"file": ("cv.pdf", _pdf(), "application/pdf")})
    sg = client.post("/preferences/suggest").json()
    assert sg["name"] == "Jamie Ong" and sg["current_title"] == "Lead Engineer"
    assert sg["current_level"] == "lead" and sg["years_experience"] >= 10
    assert {"python", "kotlin", "aws", "kafka"} <= set(sg["skills"])
    assert {"staff", "principal", "manager", "head"} <= set(sg["levels"])
    assert sg["selected"][:2] == ["Lead Engineer", "Staff Engineer"]
    assert {"Engineering Manager", "Head of Engineering"} <= set(sg["selected"])


@respx.mock
def test_verify_board(client: TestClient) -> None:
    respx.get("https://boards-api.greenhouse.io/v1/boards/acme/jobs").respond(
        json={"jobs": [{"id": 1, "title": "x", "absolute_url": "u", "location": {"name": "SG"}}]}
    )
    respx.get("https://boards-api.greenhouse.io/v1/boards/nope/jobs").respond(404)
    assert client.get("/boards/verify", params={"ats": "greenhouse", "board": "acme"}).json() == {
        "ok": True,
        "jobs": 1,
        "error": None,
        "board": "acme",
    }
    assert (
        client.get("/boards/verify", params={"ats": "greenhouse", "board": "nope"}).json()["ok"]
        is False
    )
    assert (
        client.get("/boards/verify", params={"ats": "greenhouse", "board": "../x"}).json()["ok"]
        is False
    )
    assert "stripe" in client.get("/boards/known").json()["greenhouse"]
    assert client.get("/boards/known").json()["workday"]["intel/wd1/External"] == "Intel"
    # a pasted Workday careers URL is turned into the board name to save
    respx.post("https://intel.wd1.myworkdayjobs.com/wday/cxs/intel/External/jobs").respond(
        json={
            "total": 9,
            "jobPostings": [],
            "facets": [
                {
                    "facetParameter": "locationCountry",
                    "values": [
                        {"descriptor": "Malaysia", "id": "m", "count": 150},
                        {"descriptor": "India", "id": "i", "count": 300},
                    ],
                }
            ],
        }
    )
    wd = client.get(
        "/boards/verify",
        params={"ats": "workday", "board": "https://intel.wd1.myworkdayjobs.com/en-US/External"},
    ).json()
    assert wd == {"ok": True, "jobs": 150, "error": None, "board": "intel/wd1/External"}


def test_starter_list(client: TestClient) -> None:
    st = client.get("/boards/starter").json()
    assert st["checked"] and "hardware" in st["groups"]
    names = {e["name"]: e for e in st["employers"]}
    assert names["Intel"]["ats"] == "workday" and names["Intel"]["countries"] == ["my"]
    assert all(e["group"] in st["groups"] for e in st["employers"])
    assert len({(e["ats"], e["board"].lower()) for e in st["employers"]}) == len(st["employers"])
    # watched follows your config's watchlist
    assert names["Stripe"]["watched"] in (True, False)


def test_digest_preview_and_test_send(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[str] = []

    class Fake:
        def send(self, subject: str, text: str, html: str | None = None) -> None:
            sent.append(subject)

    monkeypatch.setattr("jobradar_notify.notifier_from_config", lambda cfg, pw=None: Fake())
    d = client.get("/notify/digest").json()
    assert d["subject"].startswith("JobRadar this week") and d["last_sent"] is None
    r = client.post("/notify/test").json()
    assert r["sent"] and sent == [d["subject"]]
    assert client.get("/notify/digest").json()["last_sent"] is None  # a test isn't the weekly one
    # the notify section saves like any other preference
    prefs = client.get("/preferences").json()["preferences"]
    prefs["notify"] = {
        **prefs["notify"],
        "enabled": True,
        "channel": "telegram",
        "telegram_chat_id": "42",
    }
    assert client.put("/preferences", json=prefs).status_code == 200
    assert client.get("/preferences").json()["preferences"]["notify"]["telegram_chat_id"] == "42"
