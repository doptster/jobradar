import json

from jobradar_core.models import Job, Level
from jobradar_llm.fake import FakeProvider
from jobradar_prep import (
    MockSession,
    grade_answer,
    new_session,
    pick_questions,
    weak_categories,
)
from jobradar_resume.tailor import find_new_claims

HEAD = Job.model_validate(
    {
        "title": "Head of Engineering",
        "company": "InsureCo",
        "url": "https://x.example/1",
        "level": Level.HEAD,
        "description": "Build and hire a team of 10. Own the roadmap.",
    }
)
ROLE = {
    "jd_mgmt": 0.7,
    "demands": [
        {
            "signal": "hiring",
            "label": "hiring and growing teams",
            "jd_line": "hire a team of 10",
            "resume_line": None,
        },
        {
            "signal": "strategy",
            "label": "strategy",
            "jd_line": "Own the roadmap",
            "resume_line": None,
        },
        {
            "signal": "manage_managers",
            "label": "managing managers",
            "jd_line": "lead managers",
            "resume_line": None,
        },
        {
            "signal": "people_lead",
            "label": "leading a team",
            "jd_line": "lead",
            "resume_line": "Led a team of 6",
        },
        {
            "signal": "people_lead",
            "label": "leading a team",
            "jd_line": "lead again",
            "resume_line": "Led 6",
        },
    ],
}
RESUME = "Jane Tan\nLead Engineer, PayCo\n- Led a team of 6 engineers building payments\n"


def test_gaps_first_then_strengths_then_the_roles_nature() -> None:
    qs = pick_questions(HEAD, ROLE)
    assert len(qs) == 5
    assert [q.gap for q in qs[:2]] == [True, True] and qs[0].proves == "hiring and growing teams"
    assert qs[2].proves == "leading a team" and not qs[2].gap  # max 2 gaps; no repeats
    assert sum(q.proves == "leading a team" for q in qs) == 1
    assert "hard feedback" in qs[3].question  # management-heavy role: leadership fallback
    ic = pick_questions(HEAD, {"jd_mgmt": 0.1, "demands": []})
    assert "production incident" in ic[0].question and any("InsureCo" in q.question for q in ic)


def test_grade_keeps_a_grounded_stronger_answer() -> None:
    q = pick_questions(HEAD, ROLE)[2]
    reply = {
        "score": 3,
        "worked": ["Clear result"],
        "missing": ["Numbers"],
        "stronger": "At PayCo I led a team of 6 engineers building payments. [add: the delivery date]",
    }
    llm = FakeProvider(responses={"Score the answer": json.dumps(reply)})
    g = grade_answer(llm, HEAD, q, "I led my team to ship on time.", RESUME, find_new_claims)
    assert g.score == 3 and g.stronger and g.note is None
    assert "leading a team" in llm.calls[0]["messages"][0].content  # what it should prove


def test_grade_drops_a_stronger_answer_with_invented_facts() -> None:
    q = pick_questions(HEAD, ROLE)[0]
    reply = {
        "score": 9,
        "worked": [],
        "missing": ["a, b, c, d"],
        "stronger": "I hired 25 engineers at Grab.",
    }
    llm = FakeProvider(responses={"Score the answer": json.dumps(reply)})
    g = grade_answer(llm, HEAD, q, "I helped interview people.", RESUME, find_new_claims)
    assert g.score == 5  # clamped
    assert g.stronger is None and g.note and "25" in g.note and "Grab" in g.note


def test_weak_answers_name_the_categories_to_practise() -> None:
    s = new_session("app1", HEAD, ROLE)
    llm = FakeProvider(
        responses={
            "Score the answer": json.dumps(
                {"score": 1, "worked": [], "missing": [], "stronger": ""}
            )
        }
    )
    s.grades[0] = grade_answer(llm, HEAD, s.questions[0], "Not sure.", RESUME)
    again = MockSession.model_validate(json.loads(s.model_dump_json()))  # stored and read back
    assert again.grades[0].score == 1 and not again.done
    assert weak_categories([again]) == ["leadership"]


GROWTH = Job.model_validate(
    {
        "title": "Engineering Lead, Full Stack",
        "company": "PayCo",
        "url": "https://x.example/2",
        "level": Level.LEAD,
        "description": (
            "Lead a full-stack growth team.\nStrong React, Next.js and TypeScript.\n"
            "Backend in Python or Kotlin.\nExperience in payments is a plus."
        ),
    }
)
STRENGTHS = {
    "jd_mgmt": 0.0,
    "demands": [
        {"signal": "mentoring", "label": "mentoring", "jd_line": "m", "resume_line": "Mentored"},
        {"signal": "architecture", "label": "architecture", "jd_line": "a", "resume_line": "A"},
    ],
}


def test_skill_gaps_get_a_question_when_the_role_has_none() -> None:
    gaps = ["python", "kotlin", "typescript", "payments", "Hiring (the job says: x)"]
    qs = pick_questions(GROWTH, STRENGTHS, gaps)
    assert len(qs) == 5 and [q.gap for q in qs] == [True, True, False, False, False]
    # skills with their own question come first, in the job's order
    assert "TypeScript" in qs[0].question and qs[0].proves.startswith("TypeScript (the job lists")
    assert qs[0].jd_line == "Strong React, Next.js and TypeScript."
    assert "payment flow" in qs[1].question and qs[1].jd_line == "Experience in payments is a plus."
    assert [q.proves for q in qs[2:4]] == ["mentoring", "architecture"]
    # a language the job offers as one option ("Python or Kotlin") gets no question...
    assert not any(q.gap for q in pick_questions(GROWTH, STRENGTHS, ["python", "graphql"]))
    # ...one it requires does, once
    rust = GROWTH.model_copy(update={"description": "We write Rust and Go."})
    qs = pick_questions(rust, STRENGTHS, ["rust", "go"])
    assert [q.gap for q in qs].count(True) == 1 and "Rust" in qs[0].question
    assert qs[0].category == "behavioural" and qs[0].jd_line == "We write Rust and Go."
    # the role's own gaps come first and use up the gap slots
    assert not any("TypeScript" in q.question for q in pick_questions(HEAD, ROLE, gaps))


CV = """Sam Lee
sam@example.com | +65 9123 4567
Engineering Lead, ShopCo (2021-now)
- Led a team of 8 engineers across web and mobile checkout
� Cut checkout latency by 40% by moving pricing to a Redis
cache, serving 2 million users
- Designed the TypeScript design system used by 5 product teams
Skills: React, TypeScript, Python
"""


def test_resume_lines_skip_headings_and_contact_details() -> None:
    from jobradar_prep.mock import resume_lines

    lines = resume_lines(CV)
    assert lines[0].startswith("Led a team of 8") and len(lines) == 3
    assert not any("@" in x or "Skills" in x for x in lines)
    assert lines[1].startswith("Cut checkout") and lines[1].endswith("2 million users")
    from jobradar_prep.mock import _METRIC

    assert [m.group(0) for m in _METRIC.finditer(lines[1])] == ["40%", "2 million users"]


def test_a_mock_digs_into_one_resume_line() -> None:
    qs = pick_questions(GROWTH.model_copy(update={"skills": ["typescript"]}), STRENGTHS, [], CV)
    deep = [q for q in qs if q.resume_line]
    # a number and a job skill beat the rest; the question quotes the line and the number
    assert len(deep) == 1 and "the 40% figure" in deep[0].question
    assert deep[0].resume_line and deep[0].resume_line.endswith(
        "Redis cache, serving 2 million users"
    )
    assert deep[0].proves == "your own part in what your resume claims"


def test_resume_focus_makes_every_question_a_deep_dive() -> None:
    from jobradar_prep.mock import resume_questions

    job = GROWTH.model_copy(update={"skills": ["typescript"]})
    qs = pick_questions(job, STRENGTHS, ["typescript"], CV, focus="resume")
    assert len(qs) == 5 and [bool(q.resume_line) for q in qs] == [True] * 3 + [False] * 2
    assert not any(q.gap for q in qs)  # filled with strengths, not gaps
    cats = {q.category for q in resume_questions(job, CV, 3)}
    assert cats == {"behavioural", "system_design", "leadership"}
    s = new_session("a", job, STRENGTHS, None, CV, "resume")
    assert s.focus == "resume" and s.questions[0].resume_line
    assert resume_questions(job, "", 3) == [] and resume_questions(job, CV, 0) == []
    # the first verb decides: "Drive ... design reviews" is a leadership story
    gov = "- Drive system design reviews and mentor engineers across four product teams"
    assert resume_questions(job, gov, 1)[0].category == "leadership"


def test_follow_up_answers_count_as_the_candidates_own_words() -> None:
    from jobradar_prep import FollowUp, make_grade

    ups = [
        FollowUp(question="How did you measure it?", answer="p95 went from 800ms to 480ms"),
        FollowUp(question=" ", answer="skipped"),
        FollowUp(question="And then?", answer="x"),
        FollowUp(question="More?", answer="y"),
    ]
    g = make_grade(
        "I cut latency.",
        4,
        [],
        [],
        "p95 went from 800ms to 480ms.",
        RESUME,
        find_new_claims,
        follow_ups=ups,
    )
    assert g.stronger and g.note is None  # 800ms is in a follow-up answer, not invented
    assert [f.answer for f in g.follow_ups] == ["p95 went from 800ms to 480ms", "x"]  # max 2
    g = make_grade(
        "I cut latency.", 4, [], [], "p95 went from 800ms to 480ms.", RESUME, find_new_claims
    )
    assert g.stronger is None and "800" in (g.note or "")


def test_shared_grading_rules() -> None:
    from jobradar_prep.grading import FollowUp, answered, points, score_1_to_5

    assert [score_1_to_5(x) for x in (0, 3, "4", 9, None, "x")] == [1, 3, 4, 5, 1, 1]
    assert points(["a", " ", "b", "c", "d"]) == ["a", "b", "c"]
    ups = [FollowUp(question="q", answer=""), *[FollowUp(question="q", answer="a")] * 3]
    assert len(answered(ups, 2)) == 2 and answered(None, 2) == []
