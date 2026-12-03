from datetime import UTC, datetime, timedelta
from pathlib import Path

from jobradar_core.config import load_config
from jobradar_core.models import Country, Job
from jobradar_orchestrator import dismiss_board, suggest_boards
from jobradar_orchestrator.manual import BoardHit
from jobradar_storage import JobRepo, make_engine, make_session_factory
from jobradar_storage.migrate import upgrade

ROOT = Path(__file__).parents[3]
NOW = datetime(2026, 12, 4, tzinfo=UTC)


def _job(company: str, source: str, n: int = 0) -> Job:
    return Job(
        title=f"Engineer {n}",
        company=company,
        url=f"https://x/{company}/{n}",
        country=Country.MY,
        description="Build things.",
        sources=[f"{source}:{company}-{n}"],
    )


def _session(tmp_path: Path, monkeypatch):  # type: ignore[no-untyped-def]
    url = f"sqlite:///{tmp_path}/b.db"
    monkeypatch.setenv("JOBRADAR_DB", url)
    upgrade()
    return make_session_factory(make_engine(url))()


def test_checks_seen_companies_once_and_suggests_found_boards(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    cfg = load_config(ROOT / "config" / "config.example.yaml")
    with _session(tmp_path, monkeypatch) as s:
        repo = JobRepo(s)
        for j in [
            _job("Acme Insure", "email_alerts", 1),
            _job("Acme Insure", "email_alerts", 2),
            _job("Nomad Labs", "manual"),
            _job("Hays Recruitment", "email_alerts"),  # a recruiter: never checked
            _job("Crawled Co", "greenhouse"),  # came from a board you watch
        ]:
            repo.upsert(j)
        s.commit()
        calls: list[str] = []

        def probe(name: str) -> BoardHit | None:
            calls.append(name)
            return BoardHit(ats="lever", board="acmeinsure", jobs=7) if "Acme" in name else None

        found = suggest_boards(cfg, s, now=NOW, probe=probe)
        assert sorted(calls) == ["Acme Insure", "Nomad Labs"]
        assert [(b.company, b.ats, b.board, b.jobs, b.seen) for b in found] == [
            ("Acme Insure", "lever", "acmeinsure", 7, 2)
        ]
        # cached: nothing is checked again soon after
        calls.clear()
        assert len(suggest_boards(cfg, s, now=NOW + timedelta(days=1), probe=probe)) == 1
        assert calls == []
        # a company with no board is re-checked after 30 days
        suggest_boards(cfg, s, now=NOW + timedelta(days=31), probe=probe)
        assert calls == ["Nomad Labs"]
        # dismissed suggestions go away; watching the board removes it too
        assert dismiss_board(s, "acme insure")
        assert suggest_boards(cfg, s, now=NOW, probe=probe) == []


def test_watched_board_is_not_suggested_and_runs_are_capped(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    cfg = load_config(ROOT / "config" / "config.example.yaml")
    with _session(tmp_path, monkeypatch) as s:
        repo = JobRepo(s)
        for i in range(15):
            repo.upsert(_job(f"Company {i:02d}", "manual", i))
        s.commit()
        calls: list[str] = []

        def probe(name: str) -> BoardHit | None:
            calls.append(name)
            if name == "Company 00":
                raise TimeoutError  # a network error: tried again next run
            return BoardHit(ats="greenhouse", board=name.lower().replace(" ", ""), jobs=3)

        suggest_boards(cfg, s, now=NOW, probe=probe, limit=10)
        assert len(calls) == 10
        calls.clear()
        suggest_boards(cfg, s, now=NOW, probe=probe, limit=10)
        assert len(calls) == 5  # the 5 left; Company 00 fails
        calls.clear()
        suggest_boards(cfg, s, now=NOW, probe=probe, limit=10)
        assert calls == ["Company 00"]  # a failed check isn't cached
        gh = cfg.sources["greenhouse"].model_copy(update={"boards": ["company01"]})
        cfg2 = cfg.model_copy(update={"sources": {**cfg.sources, "greenhouse": gh}})
        boards = {b.board for b in suggest_boards(cfg2, s, now=NOW, probe=probe)}
        assert "company01" not in boards and "company02" in boards
