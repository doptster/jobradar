from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import datetime
from typing import Any

from jobradar_core.models import RawJob

from .base import BoardSource

API = "https://api.smartrecruiters.com/v1/companies/{board}/postings"

#: SmartRecruiters job functions worth a detail request by default. Big employers (Bosch,
#: Western Digital) list hundreds of factory and sales roles; fetching each one's description
#: would be slow and pointless for a tech search. Override with `functions: []` for all.
DEFAULT_FUNCTIONS = ["engineering", "information_technology"]


class SmartRecruitersSource(BoardSource):
    """api.smartrecruiters.com — public, no auth. Board = the company identifier in
    jobs.smartrecruiters.com/<Company>. Lists only the configured countries (default MY, SG)
    and fetches the full ad for jobs in `functions`."""

    name = "smartrecruiters"

    def __init__(
        self,
        boards: list[str] | None = None,
        countries: list[str] | None = None,
        functions: list[str] | None = None,
        **kw: Any,
    ) -> None:
        super().__init__(boards, **kw)
        self.countries = [c.lower() for c in (countries or ["my", "sg"])]
        self.functions = DEFAULT_FUNCTIONS if functions is None else functions

    def _list(self, board: str, country: str) -> Iterator[dict[str, Any]]:
        offset = 0
        while True:
            page = self.http.get_json(
                API.format(board=board), limit=100, offset=offset, country=country
            )
            items = page.get("content") or []
            yield from items
            offset += len(items)
            if not items or offset >= int(page.get("totalFound") or 0):
                return

    def fetch_board(self, board: str) -> Iterator[RawJob]:
        for country in self.countries:
            for p in self._list(board, country):
                fn = (p.get("function") or {}).get("id")
                if self.functions and fn not in self.functions:
                    continue
                d = self.http.get_json(f"{API.format(board=board)}/{p['id']}")
                loc = d.get("location") or p.get("location") or {}
                sections = (d.get("jobAd") or {}).get("sections") or {}
                desc = "\n\n".join(
                    s.get("text", "")
                    for k in ("jobDescription", "qualifications", "additionalInformation")
                    if (s := sections.get(k))
                )
                released = p.get("releasedDate")
                where = ", ".join(x for x in (loc.get("city"), _country(loc)) if x)
                yield RawJob(
                    source=self.name,
                    external_id=f"{board}:{p['id']}",
                    url=d.get("postingUrl")
                    or f"https://jobs.smartrecruiters.com/{board}/{p['id']}",
                    title=p["name"],
                    company=self.company_name(board, (p.get("company") or {}).get("name")),
                    location=where or None,
                    description=desc,
                    employment_type=(p.get("typeOfEmployment") or {}).get("label"),
                    remote_hint=bool(loc.get("remote")) or None,
                    posted_at=datetime.fromisoformat(released.replace("Z", "+00:00"))
                    if released
                    else None,
                    payload={
                        "board": board,
                        "function": fn,
                        "experienceLevel": (p.get("experienceLevel") or {}).get("id"),
                        "hybrid": loc.get("hybrid"),
                    },
                )


_COUNTRY = {"my": "Malaysia", "sg": "Singapore"}


def _country(loc: dict[str, Any]) -> str | None:
    full = loc.get("fullLocation") or ""
    tail = re.split(r",\s*", full)[-1].strip() if full else ""
    return tail or _COUNTRY.get((loc.get("country") or "").lower())
