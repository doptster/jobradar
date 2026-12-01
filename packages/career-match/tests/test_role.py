from jobradar_career_match import compare, domains_in, fit_idf
from test_match import IC_LEAD, MANAGER

STAFF_JD = """Staff Engineer, Payments Platform
- Architect and evolve our payments platform used across teams
- Drive technical direction for the order and ledger services
- Mentor senior engineers and run system design reviews
- Improve p99 latency and throughput of payment APIs
Requirements: 8+ years, Kafka, Kotlin or Go, AWS"""

HEAD_JD = """Head of Engineering
- Lead and grow an organisation of 40 engineers across 5 teams
- Hire and develop engineering managers
- Own the engineering budget, headcount and roadmap with the executive team
- Set engineering strategy and partner with business stakeholders"""

GAMES_JD = """Senior Game Developer
- Build gameplay systems in our game engine for mobile games
- Work with artists on esports features"""

IDF = fit_idf([STAFF_JD, HEAD_JD, GAMES_JD, IC_LEAD, MANAGER])


def test_ic_lead_vs_staff_ic_role_is_strong() -> None:
    m = compare(IC_LEAD, STAFF_JD, IDF)
    assert m.parts["responsibilities"] >= 0.75 and m.parts["nature"] >= 0.65
    assert m.parts["domain"] == 1.0 and "payments" in m.jd_domains
    arch = next(d for d in m.demands if d.signal == "architecture")
    assert arch.resume_line and "Architected" in arch.resume_line
    assert m.score >= 0.7


def test_ic_lead_vs_head_role_shows_nature_gap_and_missing_demands() -> None:
    m = compare(IC_LEAD, HEAD_JD, IDF)
    assert m.jd_mgmt >= 0.55 and m.resume_mgmt < 0.3 and m.parts["nature"] < 0.5
    missing = {d.signal for d in m.demands if d.resume_line is None}
    assert "manage_managers" in missing  # (roadmap work counts as some strategy evidence)
    assert any("people/strategy management" in g for g in m.gaps)
    assert compare(IC_LEAD, STAFF_JD, IDF).score > m.score
    assert compare(MANAGER, HEAD_JD, IDF).score > m.score  # the manager fits it better


def test_domains_and_adjacency() -> None:
    assert "crypto" in domains_in("We build a crypto exchange") and domains_in("Bake bread") == []
    games = compare(IC_LEAD, GAMES_JD, IDF)
    assert games.parts["domain"] == 0.3 and any("New domain" in g for g in games.gaps)
    jd = "Staff Engineer at a crypto exchange. Architect our blockchain settlement platform."
    crypto = compare(IC_LEAD, jd, IDF)
    assert crypto.parts["domain"] == 0.6  # payments/fintech resume -> crypto is adjacent
    # one passing mention is not the company's domain; "infrastructure"/"AI" alone are not either
    once = compare(IC_LEAD, "Join our crypto team. Build AI tools and infrastructure.", IDF)
    assert once.jd_domains == [] and once.parts["domain"] == 0.7


def test_wording_similarity_orders_related_jobs_first() -> None:
    assert (
        compare(IC_LEAD, STAFF_JD, IDF).parts["wording"]
        > compare(IC_LEAD, GAMES_JD, IDF).parts["wording"]
    )


def test_deep_compare_structured() -> None:
    import json

    from jobradar_career_match import deep_compare
    from jobradar_llm.fake import FakeProvider

    reply = json.dumps(
        {
            "summary": "Hands-on IC role close to your work.",
            "overall": "strong",
            "requirements": [
                {
                    "requirement": "Architect platform",
                    "verdict": "strong",
                    "evidence": "Architected the event-driven order pipeline",
                    "advice": "Lead with this bullet",
                }
            ],
        }
    )
    llm = FakeProvider(responses={"Compare this candidate": reply})
    dc = deep_compare(llm, IC_LEAD, STAFF_JD)
    assert dc.overall == "strong" and dc.requirements[0].verdict == "strong"
    assert "Architected" in llm.calls[0]["messages"][0].content


def test_jd_boilerplate_is_not_a_responsibility() -> None:
    jd = (
        "Our story began in 2005 and we launched in 30 markets.\n"
        "We are an equal opportunity employer and value diversity when hiring.\n"
        "Please review our hiring process before your interview.\n"
        "You will design the architecture of our payments platform."
    )
    m = compare(IC_LEAD, jd, fit_idf([jd, IC_LEAD]))
    assert [d.signal for d in m.demands] == ["architecture"]
