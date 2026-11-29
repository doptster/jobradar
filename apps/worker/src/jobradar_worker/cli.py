from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Annotated

import typer
from jobradar_core import registry
from jobradar_core.config import AppConfig, load_config

app = typer.Typer(help="JobRadar — self-hosted job search copilot", no_args_is_help=True)
ConfigOpt = Annotated[Path | None, typer.Option("--config", "-c", help="Path to config.yaml")]


def _cfg(path: Path | None) -> AppConfig:
    return load_config(path)


@app.command("check-config")
def check_config(config: ConfigOpt = None) -> None:
    """Validate config.yaml and print the effective settings."""
    cfg = _cfg(config)
    typer.echo(json.dumps(cfg.model_dump(mode="json"), indent=2))
    typer.secho("config OK", fg="green")


@app.command()
def modules() -> None:
    """List installed plugin implementations per module."""
    for kind in registry.GROUPS:
        typer.echo(f"{kind:20} {', '.join(registry.available(kind)) or '-'}")


@app.command()
def migrate(config: ConfigOpt = None) -> None:
    """Apply database migrations."""
    import os

    from jobradar_storage.migrate import upgrade

    os.environ.setdefault("JOBRADAR_DB", _cfg(config).storage.database_url)
    upgrade()
    typer.secho("database up to date", fg="green")


@app.command()
def crawl(config: ConfigOpt = None) -> None:
    """Run one crawl now (fetch -> enrich -> store)."""
    from jobradar_orchestrator import CrawlPipeline
    from jobradar_storage import make_engine, make_session_factory

    cfg = _cfg(config)
    with make_session_factory(make_engine(cfg.storage.database_url))() as s:
        res = CrawlPipeline(cfg, s).run()
    typer.echo(json.dumps(res.__dict__, indent=2, default=str))
    if res.errors:
        raise typer.Exit(code=1 if not (res.discovered or res.updated) else 0)


@app.command()
def rescore(config: ConfigOpt = None) -> None:
    """Recompute fit scores for all active jobs (after changing preferences)."""
    from jobradar_orchestrator import CrawlPipeline
    from jobradar_storage import make_engine, make_session_factory

    cfg = _cfg(config)
    with make_session_factory(make_engine(cfg.storage.database_url))() as s:
        n = CrawlPipeline(cfg, s).score_all()
    typer.secho(f"scored {n} jobs", fg="green")


@app.command()
def schedule(config: ConfigOpt = None) -> None:
    """Run the crawl on `schedule.crawl_cron` forever (used by the worker container)."""
    from apscheduler.schedulers.blocking import BlockingScheduler
    from apscheduler.triggers.cron import CronTrigger

    cfg = _cfg(config)
    sched = BlockingScheduler(timezone=cfg.schedule.timezone)
    trigger = CronTrigger.from_crontab(cfg.schedule.crawl_cron, timezone=cfg.schedule.timezone)
    sched.add_job(lambda: crawl(config), trigger, id="crawl", max_instances=1, coalesce=True)
    typer.echo(f"scheduled crawl: {cfg.schedule.crawl_cron} ({cfg.schedule.timezone})")
    sched.start()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    app()


if __name__ == "__main__":
    main()
