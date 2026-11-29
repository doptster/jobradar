from __future__ import annotations

import os

from alembic import context
from jobradar_storage.db import Base, make_engine

config = context.config
target_metadata = Base.metadata


def _url() -> str:
    url = os.environ.get("JOBRADAR_DB")
    if url:
        return url
    try:
        from jobradar_core.config import load_config

        return load_config().storage.database_url
    except FileNotFoundError:
        return "sqlite:///./data/jobradar.db"


def run() -> None:
    engine = make_engine(_url())
    with engine.connect() as conn:
        context.configure(
            connection=conn,
            target_metadata=target_metadata,
            render_as_batch=conn.dialect.name == "sqlite",
        )
        with context.begin_transaction():
            context.run_migrations()


run()
