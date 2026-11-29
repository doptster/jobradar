"""Domain events + a tiny in-process event bus.

Modules talk to each other through events, never direct imports:
e.g. tracker publishes StatusChanged(to=INTERVIEWING) -> prep-planner subscribes.
The bus is swappable (Redis streams later) without touching publishers/subscribers.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from datetime import datetime
from typing import Any, TypeVar

from pydantic import BaseModel, Field

from .models import ApplicationStatus, utcnow


class DomainEvent(BaseModel):
    at: datetime = Field(default_factory=utcnow)


class JobDiscovered(DomainEvent):
    fingerprint: str
    source: str


class JobUpdated(DomainEvent):
    fingerprint: str


class JobExpired(DomainEvent):
    fingerprint: str


class CrawlCompleted(DomainEvent):
    run_id: str
    discovered: int
    updated: int
    errors: dict[str, str] = Field(default_factory=dict)


class StatusChanged(DomainEvent):
    application_id: str
    job_fingerprint: str
    from_status: ApplicationStatus | None
    to_status: ApplicationStatus


E = TypeVar("E", bound=DomainEvent)
Handler = Callable[[Any], None]


class EventBus:
    def __init__(self) -> None:
        self._subs: dict[type[DomainEvent], list[Handler]] = defaultdict(list)

    def subscribe(self, event_type: type[E], handler: Callable[[E], None]) -> None:
        self._subs[event_type].append(handler)

    def publish(self, event: DomainEvent) -> None:
        for etype, handlers in self._subs.items():
            if isinstance(event, etype):
                for h in handlers:
                    h(event)


bus = EventBus()
