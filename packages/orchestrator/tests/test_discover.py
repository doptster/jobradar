from jobradar_core.models import Country, Job
from jobradar_orchestrator.discover import base_title, learned_titles, similar_companies

PAY = (
    "Build payment APIs and card processing for merchants.\n"
    "Own the payments ledger and settlement flows.\n"
    "Work on PCI-compliant payment gateway services in Go."
)
GAME = (
    "Build gameplay systems in Unity for our mobile game.\n"
    "Ship live-ops events to millions of players.\n"
    "Work on game engine tooling and multiplayer."
)


def job(i: int, title: str, company: str, desc: str, country: Country = Country.SG) -> Job:
    return Job(
        fingerprint=f"fp{i}",
        title=title,
        company=company,
        url=f"https://x/{i}",
        country=country,
        description=desc,
    )


def test_similar_companies_ranks_by_what_you_liked() -> None:
    liked = [job(1, "Staff Engineer", "PayOne", PAY), job(2, "Lead Engineer", "PayTwo", PAY)]
    jobs = [
        *liked,
        job(3, "Senior Engineer", "CardCo", PAY.replace("Go", "Java"), Country.MY),
        job(4, "Lead Engineer", "CardCo", PAY),
        job(5, "Senior Engineer", "GameStudio", GAME),
        job(6, "Senior Engineer", "Watched Pay", PAY),
        job(7, "Senior Engineer", "Recruiter", f"Our client is a fintech.\n{PAY}"),
    ]
    jobs[6].company = "Talent Agency Sdn Bhd"
    got = similar_companies(liked, jobs, watched={"watched pay"})
    names = [c.name for c in got]
    assert names[0] == "CardCo" and "Watched Pay" not in names and "PayOne" not in names
    assert all("Agency" not in n for n in names)
    top = got[0]
    assert top.open_jobs == 2 and top.countries == ["MY", "SG"]
    assert "which you saved" in top.reasons[0] and "hiring in SG" in top.reasons
    if "GameStudio" in names:
        assert got[names.index("GameStudio")].score < top.score
    assert similar_companies([], jobs, set()) == []


def test_base_title_and_learned_titles() -> None:
    assert base_title("Staff Software Engineer, Payments (Remote)") == "Staff Software Engineer"
    assert base_title("Engineering Manager - Platform") == "Engineering Manager"
    assert base_title("Head of Engineering | KL") == "Head of Engineering"
    liked = [
        job(1, "Platform Engineering Lead, Core", "A", PAY),
        job(2, "Platform Engineering Lead (Hybrid)", "B", PAY),
        job(3, "Staff Engineer", "C", PAY),
        job(4, "Staff Engineer", "D", PAY),
        job(5, "Solutions Architect", "E", PAY),
    ]
    got = learned_titles(liked, covered=["Staff Engineer", "Lead Engineer"])
    assert [(t.title, t.count, t.companies) for t in got] == [
        ("Platform Engineering Lead", 2, ["A", "B"])
    ]
