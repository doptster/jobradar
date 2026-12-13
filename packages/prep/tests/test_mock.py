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
