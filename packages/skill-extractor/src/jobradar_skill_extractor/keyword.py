"""KeywordSkillExtractor: implements `jobradar_core.contracts.SkillExtractor`.

A curated dictionary (canonical skill -> aliases) matched on word boundaries.
Cheap, deterministic and explainable; an embedding/LLM extractor can replace it later.
Config can add skills:  modules: { skill_extractor: { impl: keyword, extra: { dbt: [dbt] } } }
"""

from __future__ import annotations

import re

SKILLS: dict[str, list[str]] = {
    # languages
    "python": ["python"],
    "java": ["java"],
    "kotlin": ["kotlin"],
    "go": ["golang", "go lang"],
    "rust": ["rust"],
    "typescript": ["typescript"],
    "javascript": ["javascript", "node.js", "nodejs", "node"],
    "scala": ["scala"],
    "c++": ["c\\+\\+"],
    "c#": ["c#", ".net", "dotnet"],
    "ruby": ["ruby", "rails"],
    "php": ["php"],
    "swift": ["swift"],
    "sql": ["sql"],
    "elixir": ["elixir"],
    # frontend / mobile
    "react": ["react", "react.js", "reactjs"],
    "react native": ["react native"],
    "next.js": ["next.js", "nextjs"],
    "vue": ["vue", "vue.js"],
    "angular": ["angular"],
    "ios": ["ios"],
    "android": ["android"],
    "flutter": ["flutter"],
    # backend / frameworks
    "spring": ["spring", "spring boot"],
    "django": ["django"],
    "fastapi": ["fastapi"],
    "nestjs": ["nestjs", "nest.js"],
    "graphql": ["graphql"],
    "grpc": ["grpc"],
    "microservices": ["microservices?", "micro-services"],
    "rest": ["rest", "restful"],
    # data
    "postgresql": ["postgres", "postgresql"],
    "mysql": ["mysql"],
    "mongodb": ["mongodb", "mongo"],
    "redis": ["redis"],
    "elasticsearch": ["elasticsearch", "opensearch"],
    "kafka": ["kafka"],
    "rabbitmq": ["rabbitmq"],
    "spark": ["spark", "pyspark"],
    "airflow": ["airflow"],
    "snowflake": ["snowflake"],
    "bigquery": ["bigquery"],
    "dynamodb": ["dynamodb"],
    "cassandra": ["cassandra"],
    "clickhouse": ["clickhouse"],
    # cloud / infra
    "aws": ["aws", "amazon web services"],
    "gcp": ["gcp", "google cloud"],
    "azure": ["azure"],
    "kubernetes": ["kubernetes", "k8s", "eks", "gke"],
    "docker": ["docker", "containers?"],
    "terraform": ["terraform"],
    "ci/cd": ["ci/cd", "ci cd", "continuous integration", "github actions", "jenkins"],
    "observability": ["observability", "prometheus", "grafana", "datadog", "opentelemetry"],
    "linux": ["linux"],
    # ai / ml
    "machine learning": ["machine learning", "ml"],
    "llm": [
        "llms?",
        "large language models?",
        "genai",
        "gen ai",
        "generative ai",
        "agentic",  # agentic AI / workflows are built on LLMs
        "ai agents?",
        "retrieval[- ]augmented generation",
        "prompt engineering",
    ],
    "pytorch": ["pytorch"],
    "tensorflow": ["tensorflow"],
    # domains
    "fintech": ["fintech", "financial services", "banking", "wealth", "investments?"],
    "payments": ["payments?", "card issuing", "acquiring"],
    "crypto": ["crypto", "blockchain", "web3", "defi"],
    "e-commerce": ["e-commerce", "ecommerce"],
    "logistics": ["logistics", "supply chain"],
    "security": ["security", "appsec", "infosec"],
    # practices / leadership
    "distributed systems": ["distributed systems?", "high availability", "scalab(le|ility)"],
    "system design": ["system design", "architecture", "architect"],
    "people management": [
        "people management",
        "line management",
        "direct reports",
        "managing engineers",
        "hiring",
        "performance reviews?",
    ],
    "mentoring": ["mentor(ing|ship)?", "coaching"],
    "agile": ["agile", "scrum", "kanban"],
    "stakeholder management": ["stakeholder management", "stakeholders"],
}


class KeywordSkillExtractor:
    name = "keyword"
    version = "0.1.0"

    def __init__(self, extra: dict[str, list[str]] | None = None, **_: object) -> None:
        table = {**SKILLS, **(extra or {})}
        self._rx = [
            (
                skill,
                re.compile(r"(?<![\w.+#-])(" + "|".join(aliases) + r")(?![\w+#-])", re.IGNORECASE),
            )
            for skill, aliases in table.items()
        ]

    def extract(self, text: str) -> list[str]:
        return [skill for skill, rx in self._rx if rx.search(text)]
