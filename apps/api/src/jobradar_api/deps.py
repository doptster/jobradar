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


SessionDep = Annotated[Session, Depends(get_session)]
ConfigDep = Annotated[AppConfig, Depends(get_config)]
