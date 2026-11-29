from __future__ import annotations

from collections.abc import Iterator
from functools import lru_cache
from typing import Any

from jobradar_core.config import AppConfig, load_config
from jobradar_storage import make_engine, make_session_factory
from sqlalchemy.orm import Session, sessionmaker


@lru_cache
def get_config() -> AppConfig:
    return load_config()


@lru_cache
def _factory() -> sessionmaker[Any]:
    return make_session_factory(make_engine(get_config().storage.database_url))


def get_session() -> Iterator[Session]:
    with _factory()() as s:
        yield s
