from __future__ import annotations

from collections.abc import Iterable
from typing import Protocol, runtime_checkable

from ..models import RawJob, SearchQuery


@runtime_checkable
class JobSource(Protocol):
    """A place jobs come from (ATS API, job board, scraper)."""

    name: str
    version: str
    #: True if the source filters by query server-side; False if it returns a
    #: company's full board (ATS) and the orchestrator filters locally.
    supports_query: bool

    def search(self, query: SearchQuery) -> Iterable[RawJob]: ...
