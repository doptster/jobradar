import pytest
from jobradar_core.events import EventBus, StatusChanged
from jobradar_core.models import Application
from jobradar_core.models import ApplicationStatus as S
from jobradar_tracker import COLUMNS, TRANSITIONS, InvalidTransition, allowed, transition


def app(status: S = S.SAVED) -> Application:
    return Application(id="a1", job_fingerprint="f", status=status)


def test_happy_path_emits_events() -> None:
    bus, seen = EventBus(), []
    bus.subscribe(StatusChanged, seen.append)
    a = app()
    for to in [S.APPLIED, S.SCREENING, S.INTERVIEWING, S.INTERVIEWING, S.OFFER, S.ACCEPTED]:
        a, _ = transition(a, to, bus=bus)
    assert a.status is S.ACCEPTED and len(a.history) == 6
    assert [e.to_status for e in seen][2] is S.INTERVIEWING


def test_invalid_transition() -> None:
    with pytest.raises(InvalidTransition):
        transition(app(S.REJECTED), S.OFFER, bus=EventBus())


def test_every_status_is_a_column_and_reachable() -> None:
    assert set(COLUMNS) == set(TRANSITIONS)
    reachable = {S.SAVED} | {t for tos in TRANSITIONS.values() for t in tos}
    assert reachable == set(S)


def test_allowed_is_ordered_like_board() -> None:
    assert allowed(S.APPLIED) == [S.SCREENING, S.INTERVIEWING, S.REJECTED, S.GHOSTED, S.WITHDRAWN]
