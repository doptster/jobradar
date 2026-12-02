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
    assert "X-WR-CALNAME:Lead\\, Acme\; KL" in ics and "\r\n" in ics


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
