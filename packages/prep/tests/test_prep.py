import json
import os
from collections import Counter
from datetime import date, timedelta
from types import SimpleNamespace as NS

import pytest
from jobradar_core.models import Job, Level, Track
from jobradar_llm.fake import FakeProvider
from jobradar_prep import (
    DEFAULT_ROUTINE,
    MIX,
    band_for,
    build_dossier,
    build_plan,
    generate_questions,
    load_bank,
    to_ics,
    weekly_routine,
)

START = date(2026, 12, 1)  # a Tuesday


def test_bank_is_well_formed() -> None:
    bank = load_bank()
    assert len({i.id for i in bank}) == len(bank) >= 20
    assert all(i.url.startswith("https://") for i in bank)
    for band in MIX:
        for cat in ("system_design", "behavioural"):
            assert any(i.category == cat and band in i.levels for i in bank), (band, cat)


def test_band_for() -> None:
    assert band_for(Level.SENIOR, Track.IC) == "ic_senior"
    assert band_for(Level.STAFF, Track.IC) == "ic_staff"
    assert band_for(Level.HEAD, Track.MANAGEMENT) == "manager"


@pytest.mark.parametrize("band", ["ic_senior", "ic_staff", "manager"])
def test_two_week_plan_mix_and_finish(band: str) -> None:
    plan = build_plan(
        band,
        START + timedelta(days=14),
        START,
        "Staff Engineer at Acme",  # type: ignore[arg-type]
        focus_skills=["kafka", "aws"],
    )
    days = {s.day for s in plan.sessions}
    assert min(days) == START and max(days) == START + timedelta(days=13)
    last2 = [s for s in plan.sessions if s.day >= START + timedelta(days=12)]
    assert {s.category for s in last2} == {"mock", "company"}
    assert "kafka" in last2[-1].title
    mins = Counter()
    for s in plan.sessions:
        if s.category in MIX[band]:  # type: ignore[index]
            mins[s.category] += s.minutes
    top = max(MIX[band], key=MIX[band].get)  # type: ignore[arg-type,index]
    assert mins.most_common(1)[0][0] == top
    for d in days:  # daily budget respected
        total = sum(s.minutes for s in plan.sessions if s.day == d)
        assert total <= (120 if d.weekday() >= 5 else 60)


def test_short_notice_plan() -> None:
    plan = build_plan("ic_staff", START + timedelta(days=2), START, "x")
    assert plan.sessions and max(s.day for s in plan.sessions) < START + timedelta(days=2)


def test_weekly_routine_spaced_repetition() -> None:
    week = date(2026, 11, 30)  # Monday
    first = weekly_routine("ic_staff", week, DEFAULT_ROUTINE, {})
    assert [s.day.weekday() for s in first] == [0, 2, 5]
    done = {s.item_id: (week, 3) for s in first if s.item_id}  # all rated easy
    nxt = weekly_routine("ic_staff", week + timedelta(days=7), DEFAULT_ROUTINE, done)
    assert not {s.item_id for s in nxt} & set(done)  # easy items wait 21 days


def test_ics() -> None:
    plan = build_plan("ic_senior", START + timedelta(days=5), START, "Lead, Acme; KL")
    ics = to_ics(plan.sessions, plan.title)
    assert ics.startswith("BEGIN:VCALENDAR") and ics.count("BEGIN:VEVENT") == len(plan.sessions)
    assert "X-WR-CALNAME:Lead\\, Acme\\; KL" in ics and "\r\n" in ics


JOB = Job(title="Staff Engineer", company="Acme Pay", url="u", description="Payments on AWS")


def test_generate_questions_uses_resume() -> None:
    reply = json.dumps(
        {
            "items": [
                {
                    "category": "system_design",
                    "question": "Design a ledger",
                    "why_asked": "payments",
                    "model_answer": "- double entry",
                }
            ]
        }
    )
    llm = FakeProvider(responses={"likely interview questions": reply})
    qs = generate_questions(llm, JOB, "ic_staff", resume_text="Led Kafka migration")
    assert qs[0].question == "Design a ledger" and qs[0].source == "generated"
    assert "Led Kafka migration" in llm.calls[0]["messages"][0].content


def test_dossier_grounded_and_fallback() -> None:
    answer = json.dumps(
        {
            "summary": "Acme Pay runs payments.",
            "talking_points": ["ledger"],
            "sources": [
                {"title": "Blog", "url": "https://acmepay.com/blog/x"},
                {"title": "Made up", "url": "https://fake.example/y"},
            ],
        }
    )

    class C:
        messages = NS(
            create=lambda **kw: NS(
                stop_reason="end_turn",
                content=[
                    NS(
                        type="web_search_tool_result",
                        content=[NS(url="https://www.acmepay.com/blog/x")],
                    ),
                    NS(type="text", text=answer),
                ],
            )
        )

    d = build_dossier(JOB, client=C())
    assert d.grounded and [s.url for s in d.sources] == ["https://acmepay.com/blog/x"]
    fb = build_dossier(JOB, llm=FakeProvider())
    assert fb.grounded is False and fb.sources == []


@pytest.mark.skipif(not os.environ.get("JOBRADAR_CHECK_LINKS"), reason="network link check (CI)")
def test_bank_links_resolve() -> None:
    import httpx

    bad: list[str] = []
    with httpx.Client(
        timeout=20, follow_redirects=True, headers={"User-Agent": "JobRadar link check"}
    ) as c:
        for item in load_bank():
            r = c.get(item.url)
            if r.status_code == 404:  # 403/429 = bot protection, not a dead link
                bad.append(f"{item.id}: {item.url}")
    assert not bad, bad


def _client(answer: str, seen: list[str]) -> object:
    class C:
        messages = NS(
            create=lambda **kw: NS(
                stop_reason="end_turn",
                content=[
                    NS(type="web_search_tool_result", content=[NS(url=u) for u in seen]),
                    NS(type="text", text=answer),
                ],
            )
        )

    return C()


def test_reviews_grounded_or_nothing() -> None:
    from jobradar_prep import review_links, summarise_reviews

    links = review_links("Acme Pay")
    assert [x.site for x in links][:2] == ["Glassdoor", "Indeed"]
    assert "site%3Aglassdoor.com+Acme+Pay+reviews" in links[0].url
    ok = json.dumps(
        {
            "found": True,
            "overall": "Mixed.",
            "ratings": ["Glassdoor 3.9/5"],
            "pros": ["pay"],
            "cons": ["hours"],
            "engineering": "",
            "sources": [
                {"title": "GD", "url": "https://www.glassdoor.com/Reviews/acme"},
                {"title": "made up", "url": "https://fake.example/r"},
            ],
        }
    )
    r = summarise_reviews("Acme Pay", _client(ok, ["https://glassdoor.com/Reviews/acme"]), "m")
    assert r.found and r.ratings == ["Glassdoor 3.9/5"] and len(r.sources) == 1
    # claims with no link from the actual search are dropped entirely
    r2 = summarise_reviews("Acme Pay", _client(ok, []), "m")
    assert not r2.found and r2.ratings == [] and r2.pros == []


def test_prep_brief_reads_the_jd() -> None:
    from jobradar_core.models import FitScore
    from jobradar_prep import prep_brief

    job = Job(
        title="Engineering Lead, Full Stack, Growth Team",
        company="PayCo",
        url="u",
        country="SG",
        level=Level.LEAD,
        description=(
            "You'll lead a full-stack team building growth experiments for activation and "
            "retention.\nBuild React web experiences and APIs.\nHire and grow the team."
        ),
    )
    fit = FitScore(
        score=80,
        impl="x",
        gaps=["react", "Hiring (the job says: “Hire”)"],
        specialty="fullstack",
        role={
            "demands": [
                {"signal": "hiring", "resume_line": None},
                {"signal": "architecture", "resume_line": "Architected X"},
            ]
        },
    )
    b = prep_brief(job, fit)
    labels = [f.label for f in b.focus]
    assert labels[:2] == ["Full-stack product engineering", "Growth and experimentation"]
    assert b.focus[1].why and "activation" in b.focus[1].why
    assert any(s.startswith("Hiring") for s in b.stories) and not any(
        s.startswith("Architecture") for s in b.stories
    )
    assert b.brush_up == ["react"] and abs(sum(b.mix.values()) - 1) < 0.02 and b.practice


def test_call_prep_questions_follow_what_the_post_leaves_out() -> None:
    from jobradar_core.models import Country, FitScore, SalaryRange
    from jobradar_prep import call_prep

    dm = Job(
        title="Head of Engineering",
        company="Recruiter (client not named)",
        url="u",
        country=Country.MY,
        level=Level.HEAD,
        description="Our client is an InsurTech. Lead distributed squads across SEA.",
    )
    fit = FitScore(
        score=52,
        impl="x",
        role={
            "jd_mgmt": 0.7,
            "resume_mgmt": 0.2,
            "demands": [{"label": "architecture", "resume_line": "Architected the order platform"}],
        },
    )
    p = call_prep(
        dm, fit, recruiter=True, needs_visa_for=["SG"], floor_mine=18000, my_currency="MYR"
    )
    ids = [q.id for q in p.questions]
    assert ids[:5] == ["client", "budget", "team", "hands_on", "mode"]
    assert "visa" not in ids  # a Malaysian job and you only need a visa for SG
    assert "~70%" in next(q for q in p.questions if q.id == "hands_on").why
    assert ids[-3:] == ["why_open", "process", "success"]
    assert p.focus == ["Architecture: “Architected the order platform”"]
    # no market data: the range comes from your minimum, in the job's currency (MYR)
    a = p.anchor
    assert (a.currency, a.floor, a.ask_low, a.ask_high) == ("MYR", 18000, 20000, 23500)
    assert "Ask for their budget first" in a.script and "go below MYR 18,000" in a.script

    sg = dm.model_copy(
        update={
            "country": Country.SG,
            "company": "Acme",
            "description": "Lead a team of 12 engineers. Hybrid, 3 days in office.",
            "salary": SalaryRange(currency="MYR", min=55000, max=70000),
        }
    )
    p2 = call_prep(
        sg, None, recruiter=False, needs_visa_for=["SG"], floor_mine=18000, my_currency="MYR"
    )
    ids2 = [q.id for q in p2.questions]
    assert ids2[0] == "visa" and "client" not in ids2 and "team" not in ids2 and "mode" not in ids2
    assert p2.anchor.currency == "SGD" and p2.anchor.basis == "the posted range"
    assert p2.anchor.ask_low and p2.anchor.ask_low >= 19000  # mid of SGD ~16.8k-21.4k, rounded


def test_call_prep_asks_about_a_hard_to_fill_role() -> None:
    from datetime import UTC, datetime

    from jobradar_core.models import Country
    from jobradar_prep.callprep import conditions, load_rules

    job = Job(
        title="Head of Engineering",
        company="Acme",
        url="u",
        country=Country.MY,
        description="Lead a team of 12. Hybrid.",
        reposts=3,
        first_seen=datetime(2026, 10, 1, tzinfo=UTC),
    )
    c = conditions(job, None, False, [], now=datetime(2026, 12, 3, tzinfo=UTC))
    assert c["hard_to_fill"] and c["urgency"] == "reposted 3\u00d7, open 9 weeks"
    rule = next(q for q in load_rules()["questions"] if q["id"] == "hard_to_fill")
    assert "(reposted 3\u00d7, open 9 weeks)" in rule["ask"].format(**c)
    fresh = job.model_copy(update={"reposts": 0, "first_seen": datetime(2026, 12, 1, tzinfo=UTC)})
    assert not conditions(fresh, None, False, [], now=datetime(2026, 12, 3, tzinfo=UTC))[
        "hard_to_fill"
    ]


def test_about_company_grounded_or_nothing() -> None:
    from jobradar_prep import about_company

    ok = json.dumps(
        {
            "found": True,
            "summary": "Acme Pay runs card payments for merchants in Southeast Asia.",
            "facts": ["Founded 2015", "HQ: Singapore"],
            "news": ["Mar 2026: raised a Series C"],
            "tech": "Go and Kafka, per its engineering blog.",
            "sources": [
                {"title": "Acme Pay: About", "url": "https://acmepay.com/about/"},
                {"title": "made up", "url": "https://fake.example/acme"},
            ],
        }
    )
    a = about_company("Acme Pay", _client(ok, ["https://www.acmepay.com/about"]), "m", "SG")
    assert a.found and a.facts == ["Founded 2015", "HQ: Singapore"]
    assert [s.url for s in a.sources] == ["https://acmepay.com/about/"]
    # nothing the search actually returned backs it up: drop the whole profile
    a2 = about_company("Acme Pay", _client(ok, []), "m")
    assert not a2.found and a2.summary == "" and a2.facts == []
    # a reply that isn't JSON is "nothing found", not a crash
    assert not about_company("Acme Pay", _client("sorry, no idea", []), "m").found


def test_practice_follows_the_jobs_themes_and_level() -> None:
    from jobradar_core.models import FitScore
    from jobradar_prep import prep_brief

    job = Job(
        title="Engineering Lead, Full Stack, Growth",
        company="PayCo",
        url="u",
        level=Level.LEAD,
        description=(
            "Drive growth experiments: A/B testing and conversion.\n"
            "Full-stack work on a React frontend.\n"
            "We build the payments platform."
        ),
    )
    ids = [i.id for i in prep_brief(job, FitScore(score=80, impl="x")).practice]
    assert ids[:3] == ["growth-feature-flags", "fe-rendering", "pay-idempotency"]
    assert "two-sum" not in ids and "lru-cache" in ids  # a lead gets staff-level practice
    assert any(i.startswith("lead-") for i in ids)  # and leadership reading
    senior = job.model_copy(update={"level": Level.SENIOR, "description": "Build APIs."})
    ids = [i.id for i in prep_brief(senior, FitScore(score=80, impl="x")).practice]
    assert "two-sum" in ids and not any(i.themes for i in load_bank() if i.id in ids)


def test_themed_items_stay_out_of_general_plans() -> None:
    plan = build_plan("ic_senior", date(2026, 12, 31), date(2026, 12, 10), "x")
    themed = {i.id for i in load_bank() if i.themes}
    assert themed and not themed & {s.item_id for s in plan.sessions}
