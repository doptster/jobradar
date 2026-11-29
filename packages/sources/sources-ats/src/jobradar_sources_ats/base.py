from __future__ import annotations

import logging
from collections.abc import Iterable, Iterator
from typing import Any

import httpx
from jobradar_core.models import RawJob, SearchQuery

from ._http import PoliteClient

log = logging.getLogger(__name__)


class BoardSource:
    """A source that lists every job on a watchlist of company boards.

    Boards ignore the search query (supports_query=False); the orchestrator calls
    `search` once per run and filters locally. A missing/broken board is logged and
    skipped so one bad token never fails the whole source.
    """

    name = "board"
    version = "0.1.0"
    supports_query = False

    def __init__(
        self,
        boards: list[str] | None = None,
        names: dict[str, str] | None = None,
        client: PoliteClient | None = None,
        **_: object,
    ) -> None:
        self.boards = list(boards or [])
        self.names = names or {}
        self.http = client or PoliteClient()
        self.board_errors: dict[str, str] = {}

    def company_name(self, board: str, fallback: str | None = None) -> str:
        return self.names.get(board) or fallback or board.replace("-", " ").title()

    def fetch_board(self, board: str) -> Iterable[RawJob]:  # pragma: no cover - abstract
        raise NotImplementedError

    def search(self, query: SearchQuery) -> Iterator[RawJob]:
        if not self.boards:
            raise ValueError(f"{self.name}: no boards configured")
        failures = 0
        for board in self.boards:
            try:
                yield from self.fetch_board(board)
            except (httpx.HTTPError, KeyError, ValueError) as e:
                failures += 1
                self.board_errors[board] = f"{type(e).__name__}: {e}"
                log.warning("%s board %r failed: %s", self.name, board, e)
        if failures == len(self.boards):
            raise RuntimeError(f"{self.name}: all boards failed: {self.board_errors}")

    @staticmethod
    def get(d: dict[str, Any], *path: str) -> Any:
        cur: Any = d
        for p in path:
            if not isinstance(cur, dict):
                return None
            cur = cur.get(p)
        return cur
