import pytest


@pytest.fixture(autouse=True)
def _no_board_probes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Adding a job or syncing email checks new companies for a job board in the
    background; tests must not reach the real ATS sites."""
    monkeypatch.setattr("jobradar_orchestrator.boards.find_board", lambda name: None)
