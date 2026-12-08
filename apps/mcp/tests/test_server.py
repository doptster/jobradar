import asyncio
from collections.abc import Iterator
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
import respx
from jobradar_mcp import server
from jobradar_mcp.client import JobRadarClient
from mcp.server.mcpserver.exceptions import ToolError

API = "http://jr.test"

# Synthetic data only (the repo is public).
JOB: dict[str, Any] = {
    "fingerprint": "abc123",
    "title": "Staff Engineer",
    "company": "Acme",
    "country": "SG",
    "city": "Singapore",
    "level": "staff",
    "url": "https://example.com/job",
    "description": "Build things. " * 10,
    "skills": ["python", "go"],
    "salary": {
        "currency": "MYR",
        "min": 39231,
        "max": 52308,
        "local_currency": "SGD",
        "local_min": 12000,
        "local_max": 16000,
    },
    "salary_estimate": None,
    "posted_at": "2026-12-01T00:00:00",
    "application_status": None,
    "ghost": None,
    "fit": {
        "score": 91.5,
        "reasons": ["Pays up to SGD 16,000/mo"],
        "components": {"salary": 1.0},
        "matched": ["python"],
        "gaps": ["go"],
        "chance": 0.3,
    },
}


@pytest.fixture
def api() -> Iterator[respx.MockRouter]:
    with respx.mock(base_url=API, assert_all_called=False) as mock:
        server.set_client(JobRadarClient(base_url=API, password=""))
        yield mock
    server.set_client(None)


def call(name: str, args: dict[str, Any] | None = None) -> Any:
    return asyncio.run(server.mcp.call_tool(name, args or {}))


def test_tools_and_safety_hints() -> None:
    tools = {t.name: t for t in asyncio.run(server.mcp.list_tools())}
    assert set(tools) == {
        "search_jobs",
        "apply_now_picks",
        "get_job",
        "recruiter_call_prep",
        "whats_new",
        "tracker",
        "tracker_reminders",
        "my_resume",
        "my_search_settings",
        "crawl_status",
        "salary_data",
        "save_to_tracker",
    }
    writes = {n for n, t in tools.items() if not (t.annotations and t.annotations.read_only_hint)}
    assert writes == {"save_to_tracker"}  # nothing that applies or sends anything


def test_search_passes_filters_and_returns_compact_rows(api: respx.MockRouter) -> None:
    route = api.get("/jobs").mock(
        return_value=httpx.Response(200, json={"items": [JOB], "total": 1, "hidden": 2})
    )
    out = server.search_jobs(
        query="staff", countries=["MY", "SG"], min_salary=10000, salary_currency="SGD", limit=500
    )
    q = parse_qs(urlsplit(str(route.calls.last.request.url)).query)
    assert q["country"] == ["MY", "SG"] and q["q"] == ["staff"] and q["limit"] == ["50"]
    assert q["salary_currency"] == ["SGD"] and "level" not in q
    assert out["total"] == 1 and out["hidden_by_tuning"] == 2
    row = out["jobs"][0]
    assert row["pay"] == "SGD 12,000-16,000/mo" and row["fit"] == 91.5
    assert "description" not in row


def test_pay_formats() -> None:
    est = {"salary": None, "salary_estimate": {"currency": "MYR", "min": 20000, "max": 25000}}
    assert server.pay(est) == "MYR 20,000-25,000/mo (estimated)"
    assert server.pay({"salary": None, "salary_estimate": None}) is None
    derived = {"currency": "MYR", "min": 20000, "max": 25000}
    derived |= {"derived_from": "SG", "derived_ratio": 0.48}
    assert server.pay({"salary": None, "salary_estimate": derived}) == (
        "MYR 20,000-25,000/mo (rough estimate: SG pay for a similar role x 0.48; too little local data)"
    )


def test_get_job_trims_description(api: respx.MockRouter, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server, "DESCRIPTION_LIMIT", 20)
    api.get("/jobs/abc123").mock(return_value=httpx.Response(200, json=JOB))
    out = server.get_job("abc123")
    assert out["description"].endswith("[...trimmed]") and len(out["description"]) < 40
    assert out["gaps"] == ["go"] and out["fit_reasons"] == ["Pays up to SGD 16,000/mo"]


def test_password_sent_url_encoded() -> None:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(200, json=[])

    c = JobRadarClient(base_url=API, password="pä ss", transport=httpx.MockTransport(handler))
    c.get("/applications")
    assert seen[0].headers["x-jobradar-key"] == "p%C3%A4%20ss"
    open_api = JobRadarClient(base_url=API, password="", transport=httpx.MockTransport(handler))
    open_api.get("/applications")
    assert "x-jobradar-key" not in seen[1].headers


def test_api_down_is_a_clear_tool_error(api: respx.MockRouter) -> None:
    api.get("/crawl/runs").mock(side_effect=httpx.ConnectError("refused"))
    with pytest.raises(ToolError, match="Is JobRadar running"):
        server.crawl_status()
    # Through the server too: the protocol layer turns this into an is_error result.
    with pytest.raises(ToolError, match="crawl_status: Can't reach the JobRadar API"):
        call("crawl_status")


def test_save_to_tracker_new_and_already_tracked(api: respx.MockRouter) -> None:
    route = api.post("/applications").mock(
        side_effect=[
            httpx.Response(201, json={"id": "app1", "job": {"title": "Staff Engineer"}}),
            httpx.Response(409, json={"detail": "already tracked"}),
        ]
    )
    assert server.save_to_tracker("abc123") == {
        "saved": True,
        "application_id": "app1",
        "job": {"title": "Staff Engineer"},
    }
    assert route.calls.last.request.content == b'{"job_fingerprint":"abc123","status":"saved"}'
    assert server.save_to_tracker("abc123")["saved"] is False


def test_whats_new_defaults_to_last_week_and_compacts_picks(api: respx.MockRouter) -> None:
    body = {"new_matches": 3, "new_picks": [{"job": JOB, "why": "fit 91"}]}
    route = api.get("/jobs/summary").mock(return_value=httpx.Response(200, json=body))
    out = server.whats_new()
    assert "since" in parse_qs(urlsplit(str(route.calls.last.request.url)).query)
    assert out["new_matches"] == 3
    assert out["new_picks"][0]["why"] == "fit 91" and "description" not in out["new_picks"][0]


def test_empty_lists_still_say_something(api: respx.MockRouter) -> None:
    # A bare empty list reaches Claude as no content; these say "0" instead.
    api.get("/applications").mock(return_value=httpx.Response(200, json=[]))
    api.get("/tracker/reminders").mock(return_value=httpx.Response(200, json=[]))
    api.get("/jobs/top-picks").mock(return_value=httpx.Response(200, json=[]))
    assert server.tracker() == {"count": 0, "applications": []}
    assert server.tracker_reminders() == {"count": 0, "reminders": []}
    assert server.apply_now_picks() == {"count": 0, "picks": []}


def test_search_settings_keeps_only_search_fields(api: respx.MockRouter) -> None:
    api.get("/preferences").mock(
        return_value=httpx.Response(
            200,
            json={"preferences": {"search": {"titles": ["Staff Engineer"]}, "email": {"x": 1}}},
        )
    )
    out = server.my_search_settings()
    assert out["titles"] == ["Staff Engineer"] and "email" not in out
