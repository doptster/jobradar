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
        "interview_prep",
        "start_mock_interview",
        "save_mock_grade",
        "mock_interview_results",
        "start_design_round",
        "save_design_stage",
        "design_round_results",
        "start_coding_round",
        "coding_round_results",
        "save_coding_grade",
    }
    writes = {n for n, t in tools.items() if not (t.annotations and t.annotations.read_only_hint)}
    # JobRadar's own data only: nothing that applies or sends anything
    assert writes == {
        "save_to_tracker",
        "start_mock_interview",
        "save_mock_grade",
        "start_design_round",
        "save_design_stage",
        "start_coding_round",
        "save_coding_grade",
    }
    assert all(not (tools[n].annotations and tools[n].annotations.open_world_hint) for n in writes)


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
    from jobradar_mcp import core

    monkeypatch.setattr(core, "DESCRIPTION_LIMIT", 20)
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


# ---- interview prep -------------------------------------------------------------------------

TRACKED = JOB | {"application_id": "app1", "application_status": "interviewing"}
QS = [
    {"question": f"Q{i}", "category": "leadership", "proves": "p", "gap": i == 0, "jd_line": None}
    for i in range(5)
]
GRADE = {"score": 3, "worked": ["w"], "missing": ["m"], "stronger": "s", "note": None}


def mock_doc(graded: int) -> dict[str, Any]:
    return {
        "id": "m1",
        "created_at": "2026-12-10T00:00:00",
        "questions": QS,
        "grades": {str(i): {**GRADE, "answer": "a"} for i in range(graded)},
    }


def test_interview_prep_gathers_everything_in_one_call(api: respx.MockRouter) -> None:
    api.get("/jobs/abc123").mock(return_value=httpx.Response(200, json=TRACKED))
    api.get("/prep/about").mock(
        return_value=httpx.Response(200, json={"recruiter": False, "known": {"open_jobs": 3}})
    )
    api.get("/prep/brief/abc123").mock(
        return_value=httpx.Response(200, json={"loop": "Staff loop", "stories": ["hiring"]})
    )
    api.get("/resume").mock(return_value=httpx.Response(200, json={"text": "x" * 9000}))
    api.get("/prep/plan/app1").mock(
        return_value=httpx.Response(
            200,
            json={"interview_date": "2026-12-20", "sessions": [{"done": True}, {"done": False}]},
        )
    )
    api.get("/prep/mock/app1").mock(return_value=httpx.Response(200, json=mock_doc(2)))
    api.get("/prep/design/app1").mock(
        return_value=httpx.Response(200, json={"summary": {"graded": 3, "of": 7}})
    )
    out = server.interview_prep("abc123")
    assert out["job"]["title"] == "Staff Engineer" and out["prep_brief"]["loop"] == "Staff loop"
    assert out["company"]["jobradar_knows"] == {"open_jobs": 3}
    assert out["resume"]["text"].endswith("[...trimmed]") and len(out["resume"]["text"]) < 8100
    t = out["tracker"]
    assert t["interview_date"] == "2026-12-20" and t["prep_sessions_done"] == "1 of 2"
    assert t["last_mock_interview"]["graded"] == 2 and t["last_mock_interview"]["of"] == 5
    assert t["last_design_round"] == {"graded": 3, "of": 7}


def test_interview_prep_for_an_untracked_job(api: respx.MockRouter) -> None:
    api.get("/jobs/abc123").mock(return_value=httpx.Response(200, json=JOB))
    api.get("/prep/about").mock(return_value=httpx.Response(200, json={}))
    api.get("/prep/brief/abc123").mock(return_value=httpx.Response(200, json={}))
    api.get("/resume").mock(return_value=httpx.Response(200, json={}))
    out = server.interview_prep("abc123")
    assert out["tracker"] is None and "description_missing" not in out
    api.get("/jobs/abc123").mock(return_value=httpx.Response(200, json=JOB | {"description": ""}))
    assert "paste the job description" in server.interview_prep("abc123")["description_missing"]


def test_mock_interview_needs_a_tracked_job(api: respx.MockRouter) -> None:
    api.get("/jobs/abc123").mock(return_value=httpx.Response(200, json=JOB))
    with pytest.raises(ToolError, match="save_to_tracker"):
        server.start_mock_interview("abc123")


def test_mock_interview_continues_an_unfinished_set(api: respx.MockRouter) -> None:
    api.get("/jobs/abc123").mock(return_value=httpx.Response(200, json=TRACKED))
    api.get("/prep/mock/app1").mock(return_value=httpx.Response(200, json=mock_doc(2)))
    api.get("/prep/rubric").mock(return_value=httpx.Response(200, json={"weak_score": 2}))
    api.get("/resume").mock(return_value=httpx.Response(200, json={"text": "cv"}))
    new = api.post("/prep/mock/app1").mock(return_value=httpx.Response(201, json=mock_doc(0)))
    out = server.start_mock_interview("abc123")
    assert not new.called
    assert [q["graded"] for q in out["questions"]] == [True, True, False, False, False]
    assert out["questions"][0]["about_a_gap"] is True and out["rubric"] == {"weak_score": 2}
    server.start_mock_interview("abc123", fresh=True)  # a new set on request
    assert parse_qs(urlsplit(str(new.calls.last.request.url)).query)["grader"] == ["claude"]
    assert "follow-up" in out["how_to_run"]
    n = new.call_count
    server.start_mock_interview("abc123", focus="resume")  # another focus: a new set
    assert new.call_count == n + 1
    assert parse_qs(urlsplit(str(new.calls.last.request.url)).query)["focus"] == ["resume"]


def test_mock_interview_starts_anew_after_a_finished_one(api: respx.MockRouter) -> None:
    api.get("/jobs/abc123").mock(return_value=httpx.Response(200, json=TRACKED))
    api.get("/prep/mock/app1").mock(return_value=httpx.Response(200, json=mock_doc(5)))
    api.get("/prep/rubric").mock(return_value=httpx.Response(200, json={}))
    api.get("/resume").mock(return_value=httpx.Response(200, json={}))
    new = api.post("/prep/mock/app1").mock(return_value=httpx.Response(201, json=mock_doc(0)))
    assert not any(q["graded"] for q in server.start_mock_interview("abc123")["questions"])
    assert new.called


def test_save_mock_grade_reports_the_next_question_and_the_end(api: respx.MockRouter) -> None:
    api.get("/jobs/abc123").mock(return_value=httpx.Response(200, json=TRACKED))
    post = api.post("/prep/mock/app1/grade").mock(return_value=httpx.Response(200, json=GRADE))
    after = api.get("/prep/mock/app1").mock(return_value=httpx.Response(200, json=mock_doc(1)))
    ups = [{"question": "How?", "answer": "Like so"}]
    out = server.save_mock_grade("abc123", 0, "my answer", 3, ["w"], ["m"], "s", ups)
    sent = post.calls.last.request.content
    assert b'"index":0' in sent and b'"stronger":"s"' in sent and b'"score":3' in sent
    assert b'"follow_ups":[{"question":"How?","answer":"Like so"}]' in sent
    assert out["saved"]["score"] == 3 and out["next_question"]["index"] == 1
    assert out["finished"] is False and out["results"] is None
    after.mock(return_value=httpx.Response(200, json=mock_doc(5)))
    out = server.save_mock_grade("abc123", 4, "last", 4, [], [], None)
    assert out["finished"] is True and out["results"]["graded"] == 5


def test_mock_results_without_a_mock(api: respx.MockRouter) -> None:
    api.get("/jobs/abc123").mock(return_value=httpx.Response(200, json=TRACKED))
    api.get("/prep/mock/app1").mock(return_value=httpx.Response(404, json={"detail": "none"}))
    assert "No mock interview" in server.mock_interview_results("abc123")["message"]


def test_shortcuts_are_listed_and_name_the_job() -> None:
    prompts = {p.name: p for p in asyncio.run(server.mcp.list_prompts())}
    assert set(prompts) == {
        "prep_for_interview",
        "mock_interview",
        "recruiter_call",
        "resume_deep_dive",
        "system_design_round",
        "coding_round",
    }
    assert prompts["mock_interview"].title == "Mock interview"
    got = asyncio.run(
        server.mcp.get_prompt("prep_for_interview", {"job": "Staff Engineer at Acme"})
    )
    text = got.messages[0].content.text  # type: ignore[union-attr]
    assert "Staff Engineer at Acme" in text and "interview_prep" in text
    assert "never invent experience" in text
    assert "ONE artifact" in text and "Your gaps" in text and "Practice" in text


ROUND = {
    "round": {
        "title": "Real-time dispatch",
        "prompt": "Design dispatch.",
        "stages": [
            {
                "key": "requirements",
                "name": "Requirements",
                "minutes": 5,
                "ask": "A?",
                "covers": ["c1"],
            },
            {"key": "api", "name": "API", "minutes": 5, "ask": "B?", "covers": ["c2"]},
        ],
        "outline": ["Matching service"],
        "grades": {},
    },
    "summary": {"graded": 0, "of": 2},
    "rubric": {"drives": "x"},
    "tasks": ["dispatch", "partner_api"],
}
STAGE = {"score": 3, "worked": ["w"], "missing": [], "minutes": 6.5, "answer": "a"}


def with_grades(*idx: int) -> dict[str, Any]:
    r = {**ROUND["round"], "grades": {str(i): STAGE for i in idx}}
    return ROUND | {"round": r, "summary": {"graded": len(idx), "of": 2}}


def test_design_round_runs_stage_by_stage(api: respx.MockRouter) -> None:
    api.get("/jobs/abc123").mock(return_value=httpx.Response(200, json=TRACKED))
    api.get("/prep/design/app1").mock(return_value=httpx.Response(404, json={"detail": "x"}))
    new = api.post("/prep/design/app1").mock(return_value=httpx.Response(201, json=ROUND))
    out = server.start_design_round("abc123")
    assert new.called and out["task"]["title"] == "Real-time dispatch"
    assert out["stages"][0]["strong_answer_covers"] == ["c1"] and not out["stages"][0]["graded"]
    assert "save_design_stage" in out["how_to_run"]
    server.start_design_round("abc123", task="partner_api")
    assert parse_qs(urlsplit(str(new.calls.last.request.url)).query)["task"] == ["partner_api"]

    post = api.post("/prep/design/app1/grade").mock(
        return_value=httpx.Response(200, json=with_grades(0))
    )
    ups = [{"question": "Peak?", "answer": "Fri"}]
    out = server.save_design_stage("abc123", 0, "riders", 3, ["w"], [], ups)
    assert b'"follow_ups":[{"question":"Peak?"' in post.calls.last.request.content
    assert out["saved"]["minutes"] == 6.5 and out["next_stage"]["index"] == 1
    assert out["strong_answer_covers"] == ["c1"] and out["scorecard"] is None
    post.mock(return_value=httpx.Response(200, json=with_grades(0, 1)))
    out = server.save_design_stage("abc123", 1, "POST /orders", 4, [], [])
    assert out["finished"] and out["scorecard"]["graded"] == 2
    assert out["strong_design_outline"] == ["Matching service"]


def test_design_results(api: respx.MockRouter) -> None:
    api.get("/jobs/abc123").mock(return_value=httpx.Response(200, json=TRACKED))
    res = api.get("/prep/design/app1").mock(return_value=httpx.Response(404, json={}))
    assert "No system design round" in server.design_round_results("abc123")["message"]
    res.mock(return_value=httpx.Response(200, json=with_grades(0)))
    out = server.design_round_results("abc123")
    assert out["stages"][0]["grade"]["score"] == 3 and out["stages"][1]["grade"] is None


def test_new_shortcuts_ask_for_follow_ups_and_a_scorecard() -> None:
    def text(name: str) -> str:
        got = asyncio.run(server.mcp.get_prompt(name, {"job": "Staff Engineer at Acme"}))
        return got.messages[0].content.text  # type: ignore[union-attr]

    assert "follow-ups" in text("mock_interview")
    assert 'focus="resume"' in text("resume_deep_dive")
    sd = text("system_design_round")
    assert "start_design_round" in sd and "ONE artifact" in sd and "inline SVG" in sd


PROBLEM = {"title": "LRU cache", "statement": "Write it.", "tests": [{}, {}], "hints": ["Map"]}


def coding_doc(attempts: int = 0, grades: int = 0) -> dict[str, Any]:
    att = {"code": "class LRUCache {}", "passed": 2, "total": 2, "minutes": 18.5}
    return {
        "problems": [PROBLEM, PROBLEM | {"title": "Funnel"}],
        "minutes": 20,
        "attempts": {str(i): att for i in range(attempts)},
        "grades": {str(i): {"score": 4} for i in range(grades)},
    }


def test_coding_round(api: respx.MockRouter, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JOBRADAR_WEB_URL", "http://jr.web/")
    api.get("/jobs/abc123").mock(return_value=httpx.Response(200, json=TRACKED))
    got = api.get("/prep/coding/app1").mock(return_value=httpx.Response(404, json={}))
    new = api.post("/prep/coding/app1").mock(return_value=httpx.Response(201, json=coding_doc()))
    out = server.start_coding_round("abc123")
    assert new.called and out["solve_at"] == "http://jr.web/prep/coding/app1"
    assert out["problems"][0]["tests"] == 2 and out["problems"][0]["attempt"] is None
    assert "No coding round" in server.coding_round_results("abc123")["message"]

    got.mock(return_value=httpx.Response(200, json=coding_doc(attempts=1)))
    api.get("/prep/coding/rubric").mock(return_value=httpx.Response(200, json={"rubric": {}}))
    n = new.call_count
    server.start_coding_round("abc123")  # unfinished: continues it
    assert new.call_count == n
    res = server.coding_round_results("abc123")
    a = res["problems"][0]["attempt"]
    assert a["code"] == "class LRUCache {}" and a["passed"] == "2 of 2 tests"
    assert a["minutes"] == 18.5 and a["target_minutes"] == 20

    post = api.post("/prep/coding/app1/grade").mock(
        return_value=httpx.Response(200, json=coding_doc(attempts=1, grades=1))
    )
    ups = [{"question": "Complexity?", "answer": "O(1)"}]
    out = server.save_coding_grade("abc123", 0, 4, ["clean"], [], ups)
    assert b'"follow_ups":[{"question":"Complexity?"' in post.calls.last.request.content
    assert out["saved"] == {"score": 4} and out["next_problem"]["title"] == "Funnel"
    post.mock(return_value=httpx.Response(200, json=coding_doc(attempts=2, grades=2)))
    assert server.save_coding_grade("abc123", 1, 3, [], [])["finished"] is True
    sc = asyncio.run(server.mcp.get_prompt("coding_round", {"job": "x"}))
    assert "coding_round_results" in sc.messages[0].content.text  # type: ignore[union-attr]
