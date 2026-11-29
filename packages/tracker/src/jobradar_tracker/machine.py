"""Application status state machine. Pure logic: persistence is the caller's job.

saved ─▶ applying ─▶ applied ─▶ screening ─▶ interviewing ─▶ offer ─▶ accepted
                        │            │             │  ▲          │
                        └────────────┴─────────────┴──┘          └─▶ rejected (declined)
any open state ─▶ rejected | ghosted | withdrawn;  ghosted ─▶ screening | interviewing
"""

from __future__ import annotations

from jobradar_core.events import EventBus, StatusChanged
from jobradar_core.events import bus as default_bus
from jobradar_core.models import Application, ApplicationStatus, StatusTransition

S = ApplicationStatus

TRANSITIONS: dict[ApplicationStatus, set[ApplicationStatus]] = {
    S.SAVED: {S.APPLYING, S.APPLIED, S.WITHDRAWN},
    S.APPLYING: {S.APPLIED, S.SAVED, S.WITHDRAWN},
    S.APPLIED: {S.SCREENING, S.INTERVIEWING, S.REJECTED, S.GHOSTED, S.WITHDRAWN},
    S.SCREENING: {S.INTERVIEWING, S.REJECTED, S.GHOSTED, S.WITHDRAWN},
    S.INTERVIEWING: {S.INTERVIEWING, S.OFFER, S.REJECTED, S.GHOSTED, S.WITHDRAWN},
    S.OFFER: {S.ACCEPTED, S.REJECTED, S.WITHDRAWN},
    S.GHOSTED: {S.SCREENING, S.INTERVIEWING, S.REJECTED, S.WITHDRAWN},
    S.ACCEPTED: set(),
    S.REJECTED: set(),
    S.WITHDRAWN: {S.SAVED},  # changed your mind
}

#: Board columns, in display order.
COLUMNS: list[ApplicationStatus] = [
    S.SAVED,
    S.APPLYING,
    S.APPLIED,
    S.SCREENING,
    S.INTERVIEWING,
    S.OFFER,
    S.ACCEPTED,
    S.REJECTED,
    S.GHOSTED,
    S.WITHDRAWN,
]
OPEN = {S.SAVED, S.APPLYING, S.APPLIED, S.SCREENING, S.INTERVIEWING, S.OFFER}
#: Statuses that mean the employer responded (used by analytics / response predictor).
RESPONDED = {S.SCREENING, S.INTERVIEWING, S.OFFER, S.ACCEPTED}


class InvalidTransition(ValueError):
    pass


def allowed(current: ApplicationStatus) -> list[ApplicationStatus]:
    return [s for s in COLUMNS if s in TRANSITIONS[current]]


def transition(
    app: Application, to: ApplicationStatus, note: str | None = None, bus: EventBus = default_bus
) -> tuple[Application, StatusTransition]:
    if to not in TRANSITIONS[app.status]:
        raise InvalidTransition(
            f"cannot move from {app.status.value} to {to.value}; "
            f"allowed: {[s.value for s in allowed(app.status)]}"
        )
    t = StatusTransition(from_status=app.status, to_status=to, note=note)
    updated = app.model_copy(update={"status": to, "history": [*app.history, t]})
    bus.publish(
        StatusChanged(
            application_id=app.id,
            job_fingerprint=app.job_fingerprint,
            from_status=app.status,
            to_status=to,
        )
    )
    return updated, t
