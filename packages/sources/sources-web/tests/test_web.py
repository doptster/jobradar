import json
from types import SimpleNamespace as NS
from typing import Any

import pytest
from jobradar_core.models import Country, SearchQuery
from jobradar_core.testing import check_job_source
from jobradar_sources_web import WebSearchSource

ANSWER = json.dumps(
    [
        {
            "title": "Staff Engineer",
            "company": "Acme Pay",
            "location": "Kuala Lumpur",
            "url": "https://careers.acmepay.com/jobs/123?utm_source=x",
            "snippet": "Go, AWS",
        },
        {
            "title": "Head of Engineering",
            "company": "Invented Co",
            "location": "KL",
            "url": "https://invented.example/jobs/9",
            "snippet": "made up",
        },  # not in results
        {
            "title": "Lead Engineer",
            "company": "Beta",
            "location": "KL",
            "url": "https://www.linkedin.com/jobs/view/1",
            "snippet": "skip",
        },  # covered elsewhere
    ]
)


class FakeClient:
    def __init__(self, pause_first: bool = False) -> None:
        self.calls: list[dict[str, Any]] = []
        self.pause_first = pause_first
        self.messages = NS(create=self._create)

    def _create(self, **kw: Any) -> NS:
        self.calls.append(kw)
        results = NS(
            type="web_search_tool_result",
            content=[
                NS(url="https://careers.acmepay.com/jobs/123", title="Staff Engineer - Acme"),
                NS(url="https://www.linkedin.com/jobs/view/1", title="x"),
            ],
        )
        if self.pause_first and len(self.calls) == 1:
            return NS(stop_reason="pause_turn", content=[results])
        return NS(
            stop_reason="end_turn",
            content=[NS(type="server_tool_use"), results, NS(type="text", text=f"Here:\n{ANSWER}")],
        )


def test_grounded_results_only_and_request_shape() -> None:
    fake = FakeClient()
    src = WebSearchSource(client=fake)
    jobs = check_job_source(
        src, SearchQuery(title="Staff Engineer", country=Country.MY, city="Kuala Lumpur")
    )
    assert [(j.company, j.url) for j in jobs] == [
        ("Acme Pay", "https://careers.acmepay.com/jobs/123?utm_source=x")
    ]
    kw = fake.calls[0]
    assert kw["model"] == "claude-opus-5-5"
    assert kw["tools"][0]["type"] == "web_search_20260209"
    assert kw["tools"][0]["user_location"]["country"] == "MY"
    assert "Kuala Lumpur, Malaysia" in kw["messages"][0]["content"]


def test_budget_and_pause_turn() -> None:
    fake = FakeClient(pause_first=True)
    src = WebSearchSource(client=fake, max_queries=1)
    q = SearchQuery(title="Staff Engineer", country=Country.SG)
    assert len(list(src.search(q))) == 1 and len(fake.calls) == 2  # resumed after pause
    assert list(src.search(q)) == [] and len(fake.calls) == 2  # budget spent


def test_requires_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(ValueError):
        WebSearchSource()


def test_unparseable_answer_yields_nothing() -> None:
    class Bad(FakeClient):
        def _create(self, **kw: Any) -> NS:
            return NS(stop_reason="end_turn", content=[NS(type="text", text="no json here")])

    assert (
        list(WebSearchSource(client=Bad()).search(SearchQuery(title="x", country=Country.SG))) == []
    )
