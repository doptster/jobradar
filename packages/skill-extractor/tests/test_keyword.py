from jobradar_core.contracts import SkillExtractor
from jobradar_skill_extractor import KeywordSkillExtractor

S = KeywordSkillExtractor()


def test_contract() -> None:
    assert isinstance(S, SkillExtractor)


def test_extracts_canonical_names() -> None:
    text = "We use Golang, PostgreSQL and K8s on AWS. Experience with C++ and React Native a plus."
    got = S.extract(text)
    for skill in ["go", "postgresql", "kubernetes", "aws", "c++", "react native", "react"]:
        assert skill in got


def test_no_false_positive_substrings() -> None:
    got = S.extract("Javascript developers going to Django meetups")
    assert "java" not in got and "go" not in got
    assert "javascript" in got and "django" in got


def test_extra_skills() -> None:
    assert "dbt" in KeywordSkillExtractor(extra={"dbt": ["dbt"]}).extract("dbt models")


def test_agentic_ai_work_counts_as_llm() -> None:
    S = KeywordSkillExtractor()
    assert "llm" in S.extract(
        "AI-Enabled Solutions: ML model productionisation, agentic\nAI development"
    )
    assert "llm" in S.extract("Built AI agents and retrieval-augmented generation")
    assert "llm" not in S.extract("Report RAG status to the steering committee")
