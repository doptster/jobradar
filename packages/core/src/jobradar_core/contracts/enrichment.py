from __future__ import annotations

from typing import Protocol, runtime_checkable

from ..models import Job, RawJob


@runtime_checkable
class Normalizer(Protocol):
    name: str
    version: str

    def normalize(self, raw: RawJob) -> Job: ...


@runtime_checkable
class Deduper(Protocol):
    """Merge duplicates. `existing` are already-stored jobs keyed by fingerprint."""

    name: str
    version: str

    def dedupe(self, incoming: list[Job], existing: dict[str, Job]) -> list[Job]: ...


@runtime_checkable
class SkillExtractor(Protocol):
    name: str
    version: str

    def extract(self, text: str) -> list[str]: ...
