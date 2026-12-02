from jobradar_career_match.specialty import job_specialty, resume_specialties, yours
from test_match import IC_LEAD, MANAGER

SDET_JD = """Tasks:
Lead and improve test automation frameworks across UI, API, integration, smoke, regression, SIT
Maintain and stabilize Squish automated test suites, integrate tests into Jenkins pipelines
Troubleshoot automation failures and CI/CD pipeline issues, reducing flaky tests
Define automation standards and mentor testers
Strong programming and scripting skills, preferably in Python."""

BACKEND_JD = """Build microservices and REST APIs for our payments platform.
Design distributed systems on Kafka and PostgreSQL.
Own the backend services end to end."""


def test_sdet_is_qa_even_with_python_and_ci() -> None:
    s = job_specialty("Senior / Lead Software Development Engineer in Test", SDET_JD)
    assert s.primary == "qa_test" and "qa_test" in s.title_hits


def test_generic_title_uses_the_jd() -> None:
    assert job_specialty("Senior Software Engineer", BACKEND_JD).primary == "backend"
    assert job_specialty("Lead Engineer", SDET_JD).primary == "qa_test"
    # too little evidence: neutral
    assert job_specialty("Senior Engineer", "Join our fast-growing team.").primary is None
    assert job_specialty("Lead Robotics Engineer, Autonomous Mobile Robots", "").primary is None


def test_resume_specialties() -> None:
    specs = resume_specialties(IC_LEAD)
    assert yours(specs) == ["backend"] and specs[0].evidence
    assert yours(resume_specialties(MANAGER)) == []  # a people manager: no specialty -> neutral


def test_adjacent_specialties_default_to_want_and_hardware_is_its_own() -> None:
    from jobradar_career_match.specialty import default_wanted

    assert default_wanted(["backend"]) == {"backend", "fullstack", "devops_sre", "data_eng"}
    assert "qa_test" not in default_wanted(["backend"])
    assert job_specialty("Lead Mechatronics Design Engineer", "").primary == "hardware"
    chip_co = "We design semiconductor wafers.\nOur ASIC teams ship DRAM.\nFPGA and RTL work.\nPCB schematics."
    assert job_specialty("Senior Software Engineer", chip_co).primary != "hardware"


def test_work_auth_flags() -> None:
    from jobradar_career_match.work_auth import work_auth

    assert (
        work_auth("This position is open to Singapore Citizens only.", "SG").flag
        == "citizen_pr_only"
    )  # type: ignore[union-attr]
    assert work_auth("Requirements:\nSingaporeans only", "SG").flag == "citizen_pr_only"  # type: ignore[union-attr]
    assert work_auth("Open to SC/PR only.", "SG").flag == "citizen_pr_only"  # type: ignore[union-attr]
    no = work_auth("This role does not offer visa sponsorship or relocation assistance.", "SG")
    assert no and no.flag == "no_sponsorship"
    # prioritising + "do not require sponsorship", wrapped across lines: soft, not a "no"
    okx = "We will be prioritising applicants who have a current right to work in Singapore, and do\nnot require our sponsorship of a visa."
    assert work_auth(okx, "SG").flag == "prefers_local"  # type: ignore[union-attr]
    # citizens, PR or anyone authorised: not a citizens-only limit
    anyone = "Applicants must be Singapore citizens, Permanent Residents, or otherwise authorized to work."
    assert work_auth(anyone, "SG") is None
    assert work_auth("Visa is a world leader in payments.", "SG") is None
    assert work_auth("Singaporeans only", "MY") is None  # rules only cover SG
