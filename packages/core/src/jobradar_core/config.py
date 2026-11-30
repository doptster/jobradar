"""User configuration schema (config.yaml). Everything user-specific lives here."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field, field_validator

from .models import Country, Level


class RegionPref(BaseModel):
    country: Country
    cities: list[str] = Field(default_factory=list)
    remote: bool = True


class SalaryPref(BaseModel):
    currency: str = "MYR"
    min_monthly: float | None = None
    max_monthly: float | None = None
    include_estimated: bool = True
    include_unknown: bool = True


class TopPicksPrefs(BaseModel):
    """Rules for the "apply now" strip. Strict on purpose: an empty strip beats a weak pick."""

    min_fit: float = 80
    max_age_days: int = 21
    limit: int = 5


class SearchPrefs(BaseModel):
    titles: list[str] = Field(min_length=1)
    expand_titles: bool = True
    levels: list[Level] = Field(default_factory=list)
    regions: list[RegionPref] = Field(min_length=1)
    salary: SalaryPref = Field(default_factory=SalaryPref)
    posted_within_days: int = 14
    must_have: list[str] = Field(default_factory=list)
    nice_to_have: list[str] = Field(default_factory=list)
    exclude_companies: list[str] = Field(default_factory=list)
    exclude_keywords: list[str] = Field(default_factory=list)
    top_picks: TopPicksPrefs = Field(default_factory=TopPicksPrefs)


class ProfilePrefs(BaseModel):
    resume_pdf: Path | None = None
    name: str | None = None
    current_title: str | None = None
    current_level: Level = Level.UNKNOWN
    years_experience: float | None = None
    skills: list[str] = Field(default_factory=list)


class SourceConfig(BaseModel):
    """Per-source settings. Unknown keys are passed through to the source impl."""

    model_config = {"extra": "allow"}
    enabled: bool = True
    impl: str | None = None  # plugin name; defaults to the source key


class ModuleChoice(BaseModel):
    """Selects which plugin implements a module, plus impl-specific options."""

    model_config = {"extra": "allow"}
    impl: str


class ModulesConfig(BaseModel):
    title_expander: ModuleChoice = ModuleChoice(impl="taxonomy")
    normalizer: ModuleChoice = ModuleChoice(impl="default")
    deduper: ModuleChoice = ModuleChoice(impl="fingerprint")
    skill_extractor: ModuleChoice = ModuleChoice(impl="keyword")
    salary_estimator: ModuleChoice = ModuleChoice(impl="gbm")
    fit_scorer: ModuleChoice = ModuleChoice(impl="rule")
    response_predictor: ModuleChoice = ModuleChoice(impl="learned")


class LLMConfig(BaseModel):
    provider: str = "claude"
    model: str | None = None
    api_key_env: str = "ANTHROPIC_API_KEY"
    base_url: str | None = None
    max_llm_rationales_per_run: int = 25


class ScheduleConfig(BaseModel):
    crawl_cron: str = "0 2 * * 1"  # Mondays 02:00
    timezone: str = "Asia/Kuala_Lumpur"


class StorageConfig(BaseModel):
    database_url: str = "sqlite:///./data/jobradar.db"


class AppConfig(BaseModel):
    profile: ProfilePrefs = Field(default_factory=ProfilePrefs)
    search: SearchPrefs
    sources: dict[str, SourceConfig] = Field(default_factory=dict)
    modules: ModulesConfig = Field(default_factory=ModulesConfig)
    llm: LLMConfig = Field(default_factory=LLMConfig)
    schedule: ScheduleConfig = Field(default_factory=ScheduleConfig)
    storage: StorageConfig = Field(default_factory=StorageConfig)

    @field_validator("sources", mode="before")
    @classmethod
    def _coerce_bool_sources(cls, v: Any) -> Any:
        # allow `mycareersfuture: true` shorthand
        if isinstance(v, dict):
            return {k: ({"enabled": val} if isinstance(val, bool) else val) for k, val in v.items()}
        return v

    def enabled_sources(self) -> dict[str, SourceConfig]:
        return {k: v for k, v in self.sources.items() if v.enabled}


_env_re = re.compile(r"\$\{([A-Z0-9_]+)(?::-([^}]*))?\}")


def _expand_env(text: str) -> str:
    return _env_re.sub(lambda m: os.environ.get(m.group(1), m.group(2) or ""), text)


def load_config(path: str | Path | None = None) -> AppConfig:
    """Load config from `path`, $JOBRADAR_CONFIG or ./config/config.yaml.

    Values may reference environment variables as ${VAR:-default}.
    """
    p = Path(path or os.environ.get("JOBRADAR_CONFIG", "config/config.yaml"))
    data = yaml.safe_load(_expand_env(p.read_text())) or {}
    return AppConfig.model_validate(data)
