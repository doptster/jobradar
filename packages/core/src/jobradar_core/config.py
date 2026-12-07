"""User configuration schema (config.yaml). Everything user-specific lives here."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, field_validator

from .models import Country, Level


class RegionPref(BaseModel):
    country: Country
    cities: list[str] = Field(default_factory=list)
    remote: bool = True


class CountryFloor(BaseModel):
    """Your minimum for one country, e.g. SGD 12,000 for Singapore (cost of living differs)."""

    min_monthly: float | None = None
    currency: str | None = None  # default: that country's own currency


LOCAL_CURRENCY = {"MY": "MYR", "SG": "SGD"}


class SalaryPref(BaseModel):
    currency: str = "MYR"  # your currency: every salary is compared and shown in it
    min_monthly: float | None = None  # your minimum, in `min_currency` (default: `currency`)
    min_currency: str | None = None  # e.g. SGD when you think of your floor in SGD
    max_monthly: float | None = None
    include_estimated: bool = True
    include_unknown: bool = True
    # A separate minimum per country ("MY", "SG"); a country not listed uses `min_monthly`
    by_country: dict[str, CountryFloor] = Field(default_factory=dict)

    def country_floor(self, country: str | None) -> CountryFloor | None:
        """The per-country minimum that applies to `country`, if you set one."""
        c = self.by_country.get(str(country)) if country else None
        return c if c and c.min_monthly is not None else None

    def floor(self, country: str | None = None) -> float | None:
        """Your minimum monthly pay in `currency` (converted when typed in another one).
        With `country`, that country's own minimum wins when you set one."""
        from .fx import convert

        if c := self.country_floor(country):
            amount, cur = (
                c.min_monthly,
                c.currency or LOCAL_CURRENCY.get(str(country), self.currency),
            )
        else:
            amount, cur = self.min_monthly, self.min_currency or self.currency
        if amount is None:
            return None
        try:
            return convert(amount, cur, self.currency)
        except KeyError:
            return amount


class TopPicksPrefs(BaseModel):
    """Rules for the "apply now" strip. Strict on purpose: an empty strip beats a weak pick."""

    min_fit: float = 75  # the blended fit (rule + role match) rarely exceeds ~85
    max_age_days: int = 21
    limit: int = 3
    # only jobs whose pay (listed, or estimated if you use estimates) clears your minimum;
    # False also lets in jobs that don't say what they pay
    require_salary: bool = True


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
    skip_titles: list[str] = Field(default_factory=list)  # expanded titles you switched off


SpecialtyChoice = Literal["want", "ok", "hide"]
WorkAuthChoice = Literal["ignore", "ok", "hide"]
DealbreakerChoice = Literal["ignore", "lower", "hide"]


def _default_work_auth() -> dict[str, WorkAuthChoice]:
    return {"citizen_pr_only": "hide", "no_sponsorship": "hide", "prefers_local": "ok"}


class TuningPrefs(BaseModel):
    """How the finder treats each job specialty, plus title-keyword boosts.

    `specialties` maps a specialty key (backend, qa_test, mobile…) to want / ok / hide.
    Missing keys default to "want" when your resume shows that specialty (or shows none),
    otherwise "ok". "ok" jobs lose `ok_penalty` fit points; "hide" jobs are hidden.
    Title keywords to hide live in `search.exclude_keywords`.
    """

    specialties: dict[str, SpecialtyChoice] = Field(default_factory=dict)
    ok_penalty: float = Field(default=15, ge=0, le=50)
    boost_keywords: list[str] = Field(default_factory=list)
    boost_points: float = Field(default=5, ge=0, le=30)
    # Work visa: for jobs in these countries you'd need sponsorship, so jobs that say
    # "citizens / PR only", "no visa sponsorship" or "prefers local candidates" are
    # handled per `work_auth` (ignore / ok = score lower / hide).
    needs_visa_for: list[Country] = Field(default_factory=list)
    work_auth: dict[str, WorkAuthChoice] = Field(default_factory=_default_work_auth)
    # Dealbreakers (contract, on-site only, on-call, travel, startup, large corporate):
    # ignore / lower (minus `dealbreaker_penalty` points) / hide. Missing = ignore.
    dealbreakers: dict[str, DealbreakerChoice] = Field(default_factory=dict)
    dealbreaker_penalty: float = Field(default=10, ge=0, le=50)
    # After 30 "Not for me" / saved labels, nudge fit up to +-10 by what you tend to pick
    learn: bool = True


class TrackerPrefs(BaseModel):
    """When the tracker nudges you (days without any activity on an application)."""

    follow_up_days: int = 7  # applied/screening, no reply: suggest a follow-up
    ghost_days: int = 21  # suggest marking it ghosted (you confirm)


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
    career_matcher: ModuleChoice = ModuleChoice(impl="rules")


class LLMConfig(BaseModel):
    provider: str = "claude"
    model: str | None = None
    api_key_env: str = "ANTHROPIC_API_KEY"
    base_url: str | None = None
    max_llm_rationales_per_run: int = 25


class ScheduleConfig(BaseModel):
    crawl_cron: str = "0 2 * * 1"  # Mondays 02:00
    timezone: str = "Asia/Kuala_Lumpur"


class EmailConfig(BaseModel):
    """Mailbox for status emails and job alerts. Read-only IMAP; password stays in env."""

    enabled: bool = False
    host: str = "imap.gmail.com"
    username: str = ""
    password_env: str = "JOBRADAR_IMAP_PASSWORD"
    folder: str = "INBOX"
    since_days: int = 30
    use_llm: bool = True  # classify ambiguous job-related mail with the LLM
    # Read sender + subject first; download only emails that look job-related
    job_mail_only: bool = True


class StorageConfig(BaseModel):
    database_url: str = "sqlite:///./data/jobradar.db"


class NotifyPrefs(BaseModel):
    """Weekly digest: new Apply-now picks, reminders, closed jobs, boards found.
    Sent after the scheduled crawl, at most once a week. Secrets stay in env."""

    enabled: bool = False
    channel: Literal["email", "telegram"] = "email"
    # email: sent through Gmail SMTP with the same app password as email import
    email_to: str = ""  # empty = your email import address (Settings > Email)
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    # telegram: bot token in env, chat id here (message @userinfobot to find yours)
    telegram_chat_id: str = ""
    telegram_token_env: str = "JOBRADAR_TELEGRAM_TOKEN"


class AppConfig(BaseModel):
    profile: ProfilePrefs = Field(default_factory=ProfilePrefs)
    search: SearchPrefs
    sources: dict[str, SourceConfig] = Field(default_factory=dict)
    modules: ModulesConfig = Field(default_factory=ModulesConfig)
    llm: LLMConfig = Field(default_factory=LLMConfig)
    schedule: ScheduleConfig = Field(default_factory=ScheduleConfig)
    email: EmailConfig = Field(default_factory=EmailConfig)
    storage: StorageConfig = Field(default_factory=StorageConfig)
    tuning: TuningPrefs = Field(default_factory=TuningPrefs)
    tracker: TrackerPrefs = Field(default_factory=TrackerPrefs)
    notify: NotifyPrefs = Field(default_factory=NotifyPrefs)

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
    data = yaml.safe_load(_expand_env(p.read_text(encoding="utf-8"))) or {}
    return AppConfig.model_validate(data)


# ---- user-editable preferences (portal) --------------------------------------------

#: Sections a user may edit in the portal. Storage, LLM provider/keys and module
#: implementations stay in config.yaml / env (operator concerns, or secrets).
EDITABLE_SECTIONS = (
    "profile",
    "search",
    "sources",
    "schedule",
    "email",
    "fit_weights",
    "tuning",
    "notify",
)


class UserPreferences(BaseModel):
    """What the portal edits. Stored in the DB; overrides config.yaml section by section."""

    profile: ProfilePrefs | None = None
    search: SearchPrefs | None = None
    sources: dict[str, SourceConfig] | None = None
    schedule: ScheduleConfig | None = None
    email: EmailConfig | None = None
    fit_weights: dict[str, float] | None = None
    tuning: TuningPrefs | None = None
    notify: NotifyPrefs | None = None

    @field_validator("sources", mode="before")
    @classmethod
    def _coerce_bool_sources(cls, v: Any) -> Any:
        return AppConfig._coerce_bool_sources(v)


def _merge(base: dict[str, Any], over: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for k, v in over.items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def effective_config(base: AppConfig, prefs: dict[str, Any] | None) -> AppConfig:
    """config.yaml defaults overlaid with the user's saved preferences."""
    if not prefs:
        return base
    p = UserPreferences.model_validate(prefs)
    data = base.model_dump(mode="json")
    for section in ("profile", "search", "schedule", "email", "tuning", "notify"):
        val = getattr(p, section)
        if val is not None:
            data[section] = val.model_dump(mode="json")
    if p.sources is not None:
        # per-source merge so operator-only keys in config.yaml survive
        data["sources"] = _merge(
            data.get("sources", {}), {k: v.model_dump(mode="json") for k, v in p.sources.items()}
        )
    if p.fit_weights is not None:
        data["modules"]["fit_scorer"] = {**data["modules"]["fit_scorer"], "weights": p.fit_weights}
    return AppConfig.model_validate(data)


def editable_view(cfg: AppConfig) -> UserPreferences:
    fs = cfg.modules.fit_scorer.model_dump()
    return UserPreferences(
        profile=cfg.profile,
        search=cfg.search,
        sources=cfg.sources,
        schedule=cfg.schedule,
        email=cfg.email,
        fit_weights=fs.get("weights"),
        tuning=cfg.tuning,
        notify=cfg.notify,
    )
