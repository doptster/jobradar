from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime
from typing import Any

from jobradar_core.models import RawJob, SalaryPeriod

from .base import BoardSource

API = "https://api.ashbyhq.com/posting-api/job-board/{board}"


def _salary(
    j: dict[str, Any],
) -> tuple[float | None, float | None, str | None, SalaryPeriod | None]:
    for c in (j.get("compensation") or {}).get("summaryComponents") or []:
        if c.get("compensationType") == "Salary" and (c.get("minValue") or c.get("maxValue")):
            interval = (c.get("interval") or "").upper()
            period = (
                SalaryPeriod.ANNUAL
                if "YEAR" in interval
                else SalaryPeriod.MONTHLY
                if "MONTH" in interval
                else None
            )
            return c.get("minValue"), c.get("maxValue"), c.get("currencyCode"), period
    return None, None, None, None


class AshbySource(BoardSource):
    """api.ashbyhq.com/posting-api — public, no auth. Board = jobs.ashbyhq.com/<board>."""

    name = "ashby"

    def fetch_board(self, board: str) -> Iterator[RawJob]:
        data = self.http.get_json(API.format(board=board), includeCompensation="true")
        for j in data["jobs"]:
            if j.get("isListed") is False:
                continue
            lo, hi, cur, period = _salary(j)
            locs = [j.get("location")] + [
                s.get("location") for s in j.get("secondaryLocations") or []
            ]
            posted = j.get("publishedAt")
            yield RawJob(
                source=self.name,
                external_id=f"{board}:{j['id']}",
                url=j["jobUrl"],
                title=j["title"],
                company=self.company_name(board),
                location="; ".join(x for x in locs if x) or None,
                description=j.get("descriptionHtml") or j.get("descriptionPlain") or "",
                salary_min=lo,
                salary_max=hi,
                salary_currency=cur,
                salary_period=period,
                employment_type=j.get("employmentType"),
                remote_hint=(j.get("isRemote") and j.get("workplaceType") == "Remote") or None,
                posted_at=datetime.fromisoformat(posted) if posted else None,
                payload={
                    "board": board,
                    "workplaceType": j.get("workplaceType"),
                    "department": j.get("department"),
                },
            )
