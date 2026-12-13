from datetime import timedelta

from jobradar_core.models import Job, Level
from jobradar_prep import FollowUp, grade_stage, new_round, summarise, task_ids
from jobradar_prep.design import pick_task

WALLET = Job.model_validate(
    {
        "title": "Senior Engineer, Payments",
        "company": "PayCo",
        "url": "https://x.example/1",
        "level": Level.SENIOR,
        "description": "Build payouts and our FX ledger. Some growth experiments too.",
    }
)


def test_the_task_comes_from_the_jobs_business() -> None:
    assert pick_task(WALLET)["id"] == "payments_wallet"
    growth = WALLET.model_copy(
        update={"title": "Engineering Lead, Growth", "description": "Run A/B tests."}
    )
    assert pick_task(growth)["id"] == "experimentation"  # title hits count most
    plain = WALLET.model_copy(update={"title": "Engineer", "description": "Write code."})
    assert pick_task(plain)["id"] == "partner_api"
    assert pick_task(plain, "dispatch")["id"] == "dispatch"
    assert "partner_api" in task_ids() and "payments_wallet" in task_ids()


def test_a_round_has_stages_with_what_a_strong_answer_covers() -> None:
    d = new_round("app1", WALLET)
    assert d.prompt.startswith("Design a multi-currency wallet for PayCo")
    keys = [s.key for s in d.stages]
    assert keys[0] == "requirements" and "delivery" not in keys  # senior: no delivery stage
    deep = d.stages[keys.index("deep_dive")]
    assert "exactly once" in deep.ask and any("Idempotency" in c for c in deep.covers)
    assert all(s.covers for s in d.stages) and 40 <= sum(s.minutes for s in d.stages) <= 50
    lead = new_round("app1", WALLET.model_copy(update={"level": Level.LEAD}))
    assert lead.stages[-1].key == "delivery"


def test_stages_are_graded_and_timed() -> None:
    d = new_round("app1", WALLET)
    d.created_at -= timedelta(minutes=12)  # requirements took 12 minutes (target 5)
    ups = [FollowUp(question="Why?", answer="Because."), FollowUp(question=" ", answer="x")]
    g = grade_stage(d, 0, "Users are businesses...", 9, ["a", "", "b", "c", "d"], [], ups)
    assert g.score == 5 and g.worked == ["a", "b", "c"] and len(g.follow_ups) == 1
    assert g.minutes is not None and 11.9 <= g.minutes <= 12.1
    grade_stage(d, 1, "1k rps", 2, [], ["numbers"])
    s = summarise(d)
    assert s.graded == 2 and s.average == 3.5 and s.weakest == ["Rough numbers"]
    assert s.over_time == ["Requirements"] and not d.done
    d.grades[0].minutes = 600  # a long break is not slowness
    assert summarise(d).over_time == []
