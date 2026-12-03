from datetime import UTC, datetime, timedelta

from jobradar_core.models import Country, FitScore, Job
from jobradar_orchestrator.companies import company_view

NOW = datetime(2026, 12, 3, tzinfo=UTC)
INSURE = (
    "We build claims automation for insurers. Our underwriting platform prices policies.\n"
    "You will work on the claims engine, policy administration and underwriting rules.\n"
    "Insurance and insurtech experience is a plus. Payments integrations with insurers.\n"
)
SHOP = (
    "We run an online marketplace with checkout, carts and merchant tools.\n"
    "You will scale the checkout service, the catalogue and seller onboarding.\n"
    "E-commerce experience is a plus. Payments at checkout across Southeast Asia.\n"
)


def _job(
    title: str,
    company: str,
    desc: str,
    *,
    days: int = 1,
    active: bool = True,
    c: Country = Country.SG,
) -> Job:
    return Job(
        title=title,
        company=company,
        url=f"u/{company}/{title}",
        country=c,
        description=desc,
        first_seen=NOW - timedelta(days=days),
        active=active,
    )


def _world() -> list[Job]:
    return [
        _job("Backend Engineer", "Policy Labs Pte Ltd", INSURE, days=2),
        _job("Staff Engineer", "Policy Labs Pte Ltd", INSURE + "Lead the claims team.", days=10),
        _job("Lead Engineer", "Policy Labs Pte Ltd", INSURE, days=120, active=False),
        _job("Backend Engineer", "ShopCo", SHOP),
        _job("Platform Engineer", "ShopCo", SHOP + "Kubernetes."),
        # recruiter posts with the client hidden
        _job(
            "Head of Engineering",
            "Recruiter (client not named)",
            "Our client, an award-winning insurtech headquartered in Singapore, is hiring.\n"
            + INSURE,
            c=Country.MY,
        ),
        _job("Senior Engineer", "Hays", "Our client runs an online marketplace.\n" + SHOP),
    ]


def test_company_view_jobs_trend_visa_and_domains() -> None:
    jobs = _world()
    staff = jobs[1]
    fits = {
        staff.fingerprint: FitScore(
            score=90,
            impl="x",
            work_auth={
                "flag": "no_sponsor",
                "label": "No visa sponsorship",
                "quote": "no sponsorship",
            },
        ),
        jobs[0].fingerprint: FitScore(score=70, impl="x"),
    }
    v = company_view("policy labs", jobs, fits, {"policy labs"}, NOW)
    assert v is not None and v.name == "Policy Labs Pte Ltd" and v.watched
    assert (
        v.open_jobs == [staff.fingerprint, jobs[0].fingerprint] and v.closed == 1
    )  # best fit first
    assert [(s.label, s.jobs) for s in v.visa] == [("No visa sponsorship", 1)] and v.visa_of == 2
    assert len(v.weekly) == 12 and sum(w.new for w in v.weekly) == 2  # the closed one is older
    assert company_view("nobody", jobs, {}, set(), NOW) is None


def test_recruiter_post_is_guessed_for_the_company_it_reads_like() -> None:
    jobs = _world()
    v = company_view("policy labs", jobs, {}, set(), NOW)
    assert v is not None
    assert [g.title for g in v.recruiter_posts] == ["Head of Engineering"]
    reasons = " | ".join(v.recruiter_posts[0].reasons)
    assert "reads most like its job posts" in reasons and "headquartered in Singapore" in reasons
    shop = company_view("shopco", jobs, {}, set(), NOW)
    assert shop is not None and [g.company for g in shop.recruiter_posts] == ["Hays"]
