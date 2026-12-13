import sys
from pathlib import Path
from typing import Any

import pytest
from jobradar_core.models import Job, Level
from jobradar_prep import FollowUp, grade_problem, new_coding_round, pick_problems, record_attempt
from jobradar_prep.coding import problems, rules

sys.path.insert(0, str(Path(__file__).parent))
import coding_refs

JOB = Job.model_validate(
    {
        "title": "Engineering Lead, Growth",
        "company": "PayCo",
        "url": "https://x.example/1",
        "level": Level.LEAD,
        "description": "Run experiments on our onboarding funnel. Payments experience a plus.",
    }
)


def _run(p: Any, t: Any) -> Any:
    if p.kind == "class":
        obj = getattr(coding_refs, p.name)(*t.ctor)
        return [getattr(obj, op[0])(*op[1:]) for op in t.ops]
    return getattr(coding_refs, p.name)(*t.args)


@pytest.mark.parametrize("p", problems(), ids=lambda p: p.id)
def test_every_expected_value_matches_the_reference_solution(p: Any) -> None:
    assert p.tests and p.name in p.starter and p.statement.strip()
    for t in p.tests:
        assert (t.args is not None) == (p.kind == "function")
        assert _run(p, t) == t.expected, (p.id, t)


def test_one_problem_fits_the_job_and_one_is_general() -> None:
    got = [p.id for p in pick_problems(JOB)]
    assert got[0] == "funnel"  # "growth" in the title counts 3 times
    general = {p["id"] for p in rules()["problems"] if p.get("general")}
    assert got[1] in general
    again = [p.id for p in pick_problems(JOB, set(got))]  # the next round avoids the last
    assert again[0] == "apply_transfers" and again[1] in general and again[1] != got[1]
    plain = JOB.model_copy(update={"title": "Engineer", "description": "Write code."})
    assert {p.id for p in pick_problems(plain)} == general


def test_attempts_and_grades() -> None:
    r = new_coding_round("app1", JOB)
    assert len(r.problems) == 2 and r.minutes == 20
    n = len(r.problems[0].tests)
    a = record_attempt(r, 0, "function funnelCounts() {}", 99, 12.345)
    assert a.passed == n and a.total == n and a.minutes == 12.3
    assert record_attempt(r, 0, "x" * 30_000, -1, -5).passed == 0
    assert len(r.attempts[0].code) == 20_000 and r.attempts[0].minutes is None
    ups = [FollowUp(question="Complexity?", answer="O(n log n)")]
    g = grade_problem(r, 0, "4", ["clean", ""], [], ups)
    assert g.score == 4 and g.worked == ["clean"] and g.follow_ups == ups
