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
