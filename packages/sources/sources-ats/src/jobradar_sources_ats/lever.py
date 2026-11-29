from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

from jobradar_core.models import Country, RawJob, SalaryPeriod

from .base import BoardSource

API = "https://api.lever.co/v0/postings/{board}"
_INTERVAL = {"per-month-salary": SalaryPeriod.MONTHLY, "per-year-salary": SalaryPeriod.ANNUAL}


def _description(j: dict[str, Any]) -> str:
    parts = [j.get("description") or j.get("descriptionPlain") or ""]
    for li in j.get("lists", []):
        parts.append(f"<h3>{li.get('text', '')}</h3><ul>{li.get('content', '')}</ul>")
    parts.append(j.get("additional") or "")
    return "\n".join(p for p in parts if p)


class LeverSource(BoardSource):
    """api.lever.co/v0/postings — public, no auth. Board = jobs.lever.co/<board>."""

    name = "lever"

    def fetch_board(self, board: str) -> Iterator[RawJob]:
        for j in self.http.get_json(API.format(board=board), mode="json"):
            cats = j.get("categories") or {}
            sal = j.get("salaryRange") or {}
            locs = cats.get("allLocations") or [cats.get("location")]
            country = j.get("country")
            created = j.get("createdAt")
            yield RawJob(
                source=self.name,
                external_id=f"{board}:{j['id']}",
                url=j["hostedUrl"],
                title=j["text"],
                company=self.company_name(board),
                location="; ".join(x for x in locs if x) or None,
                country_hint=Country(country) if country in ("MY", "SG") else None,
                description=_description(j),
                salary_min=sal.get("min"),
                salary_max=sal.get("max"),
                salary_currency=sal.get("currency"),
                salary_period=_INTERVAL.get(sal.get("interval", "")),
                employment_type=cats.get("commitment"),
                remote_hint=(j.get("workplaceType") == "remote") or None,
                posted_at=datetime.fromtimestamp(created / 1000, UTC) if created else None,
                payload={
                    "board": board,
                    "workplaceType": j.get("workplaceType"),
                    "team": cats.get("team"),
                },
            )
