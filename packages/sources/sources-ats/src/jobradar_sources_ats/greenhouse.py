from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime

from jobradar_core.models import RawJob

from .base import BoardSource

API = "https://boards-api.greenhouse.io/v1/boards/{board}/jobs"


class GreenhouseSource(BoardSource):
    """boards-api.greenhouse.io — public, no auth. Board token = boards.greenhouse.io/<token>."""

    name = "greenhouse"

    def fetch_board(self, board: str) -> Iterator[RawJob]:
        data = self.http.get_json(API.format(board=board), content="true")
        for j in data["jobs"]:
            posted = j.get("first_published") or j.get("updated_at")
            yield RawJob(
                source=self.name,
                external_id=f"{board}:{j['id']}",
                url=j["absolute_url"],
                title=j["title"],
                company=self.company_name(board, j.get("company_name")),
                location=self.get(j, "location", "name"),
                description=j.get("content") or "",
                posted_at=datetime.fromisoformat(posted) if posted else None,
                payload={
                    "board": board,
                    "departments": [d["name"] for d in j.get("departments", [])],
                },
            )
