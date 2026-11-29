from datetime import date
from typing import Any

from jobradar_core.models import Country, SalaryPeriod, SearchQuery
from jobradar_core.testing import check_job_source
from jobradar_sources_jobspy import LinkedInSource


class FakeFrame:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows

    def to_dict(self, orient: str) -> list[dict[str, Any]]:
        return self.rows


ROWS = [
    {
        "id": "li-1",
        "job_url": "https://www.linkedin.com/jobs/view/1",
        "title": "Staff Engineer",
        "company": "Acme",
        "location": "Kuala Lumpur, Malaysia",
        "description": "Go, AWS",
        "min_amount": 25000.0,
        "max_amount": 32000.0,
        "currency": "MYR",
        "interval": "monthly",
        "date_posted": date(2026, 11, 20),
        "is_remote": False,
        "job_type": "fulltime",
    },
    {
        "id": "li-2",
        "job_url": "https://www.linkedin.com/jobs/view/2",
        "title": "Lead Engineer",
        "company": "Beta",
        "location": "Kuala Lumpur",
        "description": float("nan"),
        "min_amount": float("nan"),
        "max_amount": float("nan"),
        "currency": float("nan"),
        "interval": float("nan"),
        "date_posted": float("nan"),
        "is_remote": float("nan"),
    },
    {"id": "li-3", "job_url": None, "title": "broken"},
]


def test_maps_rows_and_skips_broken() -> None:
    calls: list[dict[str, Any]] = []

    def scraper(**kw: Any) -> FakeFrame:
        calls.append(kw)
        return FakeFrame(ROWS)

    q = SearchQuery(title="Staff Engineer", country=Country.MY, city="Kuala Lumpur")
    jobs = check_job_source(LinkedInSource(scraper=scraper), q)
    assert [j.external_id for j in jobs] == ["li-1", "li-2"]
    assert jobs[0].salary_period is SalaryPeriod.MONTHLY and jobs[0].posted_at is not None
    assert jobs[1].salary_min is None and jobs[1].description == ""
    assert calls[0]["site_name"] == ["linkedin"] and calls[0]["location"] == "Kuala Lumpur"


def test_unsupported_country_does_not_scrape() -> None:
    def boom(**kw: Any) -> FakeFrame:
        raise AssertionError("should not be called")

    q = SearchQuery(title="x", country=Country.OTHER)
    assert list(LinkedInSource(scraper=boom).search(q)) == []
