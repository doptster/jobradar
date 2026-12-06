from datetime import UTC, datetime
from email.message import EmailMessage as StdEmail
from email.utils import format_datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from jobradar_core.models import ApplicationStatus, Country, Job
from jobradar_email import ImapMailbox
from jobradar_storage import ApplicationRepo, JobRepo, make_engine, make_session_factory
from jobradar_storage.migrate import upgrade

ROOT = Path(__file__).parents[3]


def eml(frm: str, subject: str, text: str, n: int) -> bytes:
    m = StdEmail()
    m["From"], m["Subject"], m["Message-ID"] = frm, subject, f"<m{n}@x>"
    m["Date"] = format_datetime(datetime.now(UTC))
    m.set_content(text)
    return bytes(m)


class FakeIMAP:
    def __init__(self, msgs: dict[int, bytes]) -> None:
        self.msgs, self.header_fetches, self.bodies = msgs, 0, 0

    def login(self, *a: object) -> None: ...
    def select(self, *a: object, **k: object) -> tuple[str, list[bytes]]:
        return "OK", [b"2"]

    def uid(self, cmd: str, *a: object) -> tuple[str, list[object]]:
        if cmd == "SEARCH":
            return "OK", [" ".join(map(str, self.msgs)).encode()]
        if "HEADER.FIELDS" in str(a[1]):  # sender + subject only; UID after the literal
            out: list[object] = []
            for u in str(a[0]).split(","):
                head = self.msgs[int(u)].replace(b"\r\n", b"\n").split(b"\n\n")[0]
                keep = b"\n".join(
                    x for x in head.split(b"\n") if x.lower().startswith((b"from:", b"subject:"))
                )
                out += [
                    (b"1 (BODY[HEADER.FIELDS (FROM SUBJECT)] {9}", keep + b"\n\n"),
                    f" UID {u})".encode(),
                ]
            self.header_fetches += 1
            return "OK", out
        self.bodies += 1
        return "OK", [(b"x", self.msgs[int(str(a[0]))])]

    def logout(self) -> None: ...


def test_sync_then_accept_and_dismiss(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    url = f"sqlite:///{tmp_path}/i.db"
    monkeypatch.setenv("JOBRADAR_DB", url)
    monkeypatch.setenv("JOBRADAR_CONFIG", str(ROOT / "config" / "config.example.yaml"))
    from jobradar_api import deps

    deps.get_config.cache_clear()
    deps._factory.cache_clear()
    upgrade()
    sf = make_session_factory(make_engine(url))
    with sf() as s:
        job = Job(title="Staff Engineer", company="Acme Pay", url="u", country=Country.MY)
        JobRepo(s).upsert(job)
        app_id = ApplicationRepo(s).create(job.fingerprint, ApplicationStatus.APPLIED).id
        s.commit()
    fake = FakeIMAP(
        {
            3: eml(
                "Jane at Acme Pay <jane@acmepay.com>",
                "Interview: Staff Engineer",
                "Please share your availability for an interview.",
                3,
            ),
            4: eml(
                "Omega HR <hr@omega.ai>",
                "Offer of employment",
                "We are pleased to extend an offer.",
                4,
            ),
            5: eml("Digest <news@x.com>", "Weekly", "Nothing here", 5),
        }
    )
    from jobradar_core.config import load_config
    from jobradar_orchestrator import sync_mailbox

    with sf() as s:
        r = sync_mailbox(
            load_config(), s, mailbox=ImapMailbox("h", "u", "p", connect=lambda h, p: fake)
        )  # type: ignore[arg-type,return-value]
    # the newsletter is screened out by sender/subject and never downloaded
    assert (r.checked, r.fetched, r.new, r.suggestions) == (3, 2, 2, 2) and fake.bodies == 2
    with sf() as s:  # re-sync: checkpoint + message-id dedupe
        assert (
            sync_mailbox(
                load_config(), s, mailbox=ImapMailbox("h", "u", "p", connect=lambda h, p: fake)
            ).new
            == 0
        )  # type: ignore[arg-type,return-value]

    from jobradar_api.main import app

    c = TestClient(app)
    items = c.get("/inbox").json()
    assert {i["proposed_status"] for i in items} == {"interviewing", "offer"}
    interview = next(i for i in items if i["proposed_status"] == "interviewing")
    offer = next(i for i in items if i["proposed_status"] == "offer")
    assert interview["application_id"] == app_id and offer["application_id"] is None
    assert c.post(f"/inbox/{interview['id']}/accept").json()["application_id"] == app_id
    board = {col["status"]: col["items"] for col in c.get("/tracker/board").json()["columns"]}
    assert board["interviewing"][0]["id"] == app_id
    assert c.post(f"/inbox/{interview['id']}/accept").status_code == 404  # already handled
    new_app = c.post(f"/inbox/{offer['id']}/accept").json()["application_id"]
    assert (
        new_app != app_id
        and c.get("/tracker/board").json()["columns"][5]["items"][0]["job"]["company"] == "Omega"
    )
    assert c.get("/inbox").json() == []
    st = c.get("/email/status").json()
    assert st["pending"] == 0 and st["last_sync"] and st["configured"] is False
    assert c.post("/email/test").json()["ok"] is False  # no password configured
    # the app password can be saved from Settings; it's write-only
    monkeypatch.setenv("JOBRADAR_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("JOBRADAR_IMAP_PASSWORD", raising=False)
    assert c.get("/email/password").json()["source"] is None
    r = c.put("/email/password", json={"password": "abcd efgh ijkl mnop"})
    assert r.json() == {"source": "saved", "env": "JOBRADAR_IMAP_PASSWORD"}
    assert "abcd" not in c.get("/email/password").text  # never sent back
    assert c.put("/email/password", json={"password": ""}).status_code == 422
    assert c.delete("/email/password").json()["source"] is None
