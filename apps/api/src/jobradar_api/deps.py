from __future__ import annotations

from collections.abc import Iterator
from functools import lru_cache
from typing import Annotated, Any

from fastapi import Depends
from jobradar_core import registry
from jobradar_core.config import AppConfig, load_config
from jobradar_storage import make_engine, make_session_factory
from sqlalchemy.orm import Session, sessionmaker


@lru_cache
def get_config() -> AppConfig:
    return load_config()


@lru_cache
def _factory() -> sessionmaker[Any]:
    return make_session_factory(make_engine(get_config().storage.database_url))


def session_factory() -> sessionmaker[Any]:
    return _factory()


def get_session() -> Iterator[Session]:
    with _factory()() as s:
        yield s


def fit_impl(cfg: AppConfig) -> str | None:
    """`name@version` of the active fit scorer, used to join its stored results."""
    try:
        cls = registry.load("fit_scorer", cfg.modules.fit_scorer.impl)
    except registry.PluginNotFound:
        return None
    return f"{cls.name}@{cls.version}"


def get_effective_config(s: Annotated[Session, Depends(get_session)]) -> AppConfig:
    """config.yaml overlaid with the user's saved preferences (read per request)."""
    from jobradar_storage import load_effective_config

    cfg: AppConfig = load_effective_config(s, get_config())
    return cfg


SessionDep = Annotated[Session, Depends(get_session)]
ConfigDep = Annotated[AppConfig, Depends(get_effective_config)]


def get_llm() -> Any:
    """Configured LLM provider, or None when no key/endpoint is set (features degrade)."""
    import os

    from jobradar_llm import LLMError, provider_from_config

    cfg = get_config().llm
    if cfg.provider in ("claude", "openai") and not os.environ.get(cfg.api_key_env):
        return None
    try:
        return provider_from_config(cfg)
    except (LLMError, registry.PluginNotFound):
        return None


LLMDep = Annotated[Any, Depends(get_llm)]
