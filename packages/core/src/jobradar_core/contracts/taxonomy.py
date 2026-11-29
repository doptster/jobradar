from __future__ import annotations

from typing import Protocol, runtime_checkable

from pydantic import BaseModel

from ..models import Level, Track


class TitleInfo(BaseModel):
    family: str | None  # e.g. "software_engineering", "engineering_management"
    level: Level
    track: Track


@runtime_checkable
class TitleExpander(Protocol):
    """Seed titles -> related titles across levels/tracks; title -> (family, level, track)."""

    name: str
    version: str

    def expand(self, seed_titles: list[str], levels: list[Level]) -> list[str]: ...

    def classify(self, title: str, description: str = "") -> TitleInfo:
        """`description` is optional context to disambiguate generic titles."""
        ...
