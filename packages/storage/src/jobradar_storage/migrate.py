"""Programmatic Alembic entrypoint.

python -m jobradar_storage.migrate [upgrade | revision -m msg]
"""

from __future__ import annotations

import sys
from pathlib import Path

from alembic import command
from alembic.config import Config

HERE = Path(__file__).parent


def alembic_config() -> Config:
    cfg = Config()
    cfg.set_main_option("path_separator", "os")
    cfg.set_main_option("script_location", str(HERE / "migrations"))
    # Feature modules append their own version dirs here (module-owned tables).
    cfg.set_main_option("version_locations", str(HERE / "migrations" / "versions"))
    return cfg


def upgrade(rev: str = "heads") -> None:
    command.upgrade(alembic_config(), rev)


def main() -> None:
    args = sys.argv[1:] or ["upgrade"]
    if args[0] == "upgrade":
        upgrade(args[1] if len(args) > 1 else "heads")
    elif args[0] == "revision":
        msg = args[args.index("-m") + 1] if "-m" in args else "change"
        command.revision(alembic_config(), message=msg, autogenerate=True)
    else:
        raise SystemExit(f"unknown command {args[0]}")


if __name__ == "__main__":
    main()
