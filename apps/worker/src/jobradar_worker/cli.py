from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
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
    from jobradar_storage import load_effective_config, make_engine, make_session_factory

    base = _cfg(config)
    with make_session_factory(make_engine(base.storage.database_url))() as s:
        res = CrawlPipeline(load_effective_config(s, base), s).run()
    typer.echo(json.dumps(res.__dict__, indent=2, default=str))
    _suggest_boards(base)
    if res.errors:
        raise typer.Exit(code=1 if not (res.discovered or res.updated) else 0)


def _suggest_boards(base: AppConfig) -> None:
    """Check companies seen in alert emails / added jobs for their own job board."""
    from jobradar_orchestrator import suggest_boards
    from jobradar_storage import load_effective_config, make_engine, make_session_factory

    try:
        with make_session_factory(make_engine(base.storage.database_url))() as s:
            found = suggest_boards(load_effective_config(s, base), s)
        if found:
            typer.echo(f"job boards found for {len(found)} companies you've seen (see Settings)")
    except Exception as e:  # never fail a crawl or sync over this
        typer.echo(f"board check failed: {e}")


def _send_digest(base: AppConfig, force: bool = False) -> str:
    import os

    from jobradar_orchestrator.digest import send_digest
    from jobradar_storage import load_effective_config, make_engine, make_session_factory

    try:
        with make_session_factory(make_engine(base.storage.database_url))() as s:
            r = send_digest(
                load_effective_config(s, base),
                s,
                force=force,
                base_url=os.environ.get("JOBRADAR_PUBLIC_URL", ""),
            )
        return r.reason
    except Exception as e:  # never stop the scheduler over the digest
        return f"digest failed: {e}"


@app.command()
def digest(
    config: ConfigOpt = None,
    preview: Annotated[bool, typer.Option(help="Print it instead of sending")] = False,
    now: Annotated[bool, typer.Option("--send-now", help="Send even if sent this week")] = False,
) -> None:
    """Send the weekly digest (normally sent after the scheduled crawl)."""
    import os

    base = _cfg(config)
    if preview:
        from jobradar_core.models import utcnow
        from jobradar_orchestrator.digest import gather
        from jobradar_storage import load_effective_config, make_engine, make_session_factory

        with make_session_factory(make_engine(base.storage.database_url))() as s:
            d = gather(
                load_effective_config(s, base),
                s,
                utcnow(),
                os.environ.get("JOBRADAR_PUBLIC_URL", ""),
            )
        typer.echo(f"{d.subject}\n\n{d.text}")
        return
    typer.echo(_send_digest(base, force=now))


def _scheduled_crawl(config: Path | None) -> None:
    """The weekly job: crawl, then send the digest."""
    import contextlib

    with contextlib.suppress(typer.Exit):  # errors were printed; still send what we have
        crawl(config)
    typer.echo(_send_digest(_cfg(config)))


@app.command("sync-email")
def sync_email(config: ConfigOpt = None) -> None:
    """Read new emails (read-only) and queue suggested tracker updates in the inbox."""
    from jobradar_orchestrator import sync_mailbox
    from jobradar_storage import load_effective_config, make_engine, make_session_factory

    base = _cfg(config)
    with make_session_factory(make_engine(base.storage.database_url))() as s:
        cfg = load_effective_config(s, base)
        if not cfg.email.enabled:
            typer.echo("email sync is disabled (Settings > Email)")
            return
        res = sync_mailbox(cfg, s, llm=_llm(cfg))
    typer.echo(json.dumps(res.__dict__))
    _suggest_boards(base)


def _llm(cfg: AppConfig) -> object | None:
    import os

    if cfg.llm.provider in ("claude", "openai") and not os.environ.get(cfg.llm.api_key_env):
        return None
    try:
        from jobradar_llm import provider_from_config

        return provider_from_config(cfg.llm)
    except Exception:
        return None


@app.command()
def rescore(config: ConfigOpt = None) -> None:
    """Recompute fit scores for all active jobs (after changing preferences)."""
    from jobradar_orchestrator import CrawlPipeline
    from jobradar_storage import load_effective_config, make_engine, make_session_factory

    base = _cfg(config)
    with make_session_factory(make_engine(base.storage.database_url))() as s:
        n = CrawlPipeline(load_effective_config(s, base), s).score_all()
    typer.secho(f"scored {n} jobs", fg="green")


@app.command()
def schedule(config: ConfigOpt = None) -> None:
    """Run the crawl on the configured schedule forever (used by the worker container).

    The schedule can be edited in the portal; it is re-read every 5 minutes.
    """
    from apscheduler.schedulers.blocking import BlockingScheduler
    from jobradar_storage import load_effective_config, make_engine, make_session_factory

    from .catchup import cron_trigger, missed

    base = _cfg(config)
    factory = make_session_factory(make_engine(base.storage.database_url))

    def current() -> tuple[str, str]:
        with factory() as s:
            sc = load_effective_config(s, base).schedule
        return sc.crawl_cron, sc.timezone

    cron, tz = current()
    sched = BlockingScheduler(timezone=tz)
    sched.add_job(
        lambda: _scheduled_crawl(config),
        cron_trigger(cron, tz),
        id="crawl",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=None,  # a run due while the computer slept still happens on wake
    )
    state = {"cron": cron, "tz": tz}

    from jobradar_storage import CrawlRunRepo

    with factory() as s:
        runs = CrawlRunRepo(s).latest(1)
    if missed(cron, tz, runs[0].started_at if runs else None, datetime.now(UTC)):
        typer.echo("a scheduled crawl was missed while JobRadar was off; crawling in 1 minute")
        sched.add_job(
            lambda: _scheduled_crawl(config),
            "date",
            run_date=datetime.now(UTC) + timedelta(minutes=1),
            id="catch-up",
        )

    def refresh() -> None:
        c, z = current()
        if (c, z) != (state["cron"], state["tz"]):
            sched.reschedule_job("crawl", trigger=cron_trigger(c, z))
            state.update(cron=c, tz=z)
            typer.echo(f"schedule changed: {c} ({z})")

    sched.add_job(refresh, "interval", minutes=5, id="refresh-schedule")

    def email_tick() -> None:
        try:
            sync_email(config)
        except Exception as e:  # never let a mailbox problem stop the scheduler
            typer.echo(f"email sync failed: {e}")

    sched.add_job(email_tick, "interval", minutes=30, id="email-sync", max_instances=1)
    typer.echo(f"scheduled crawl: {cron} ({tz})")
    sched.start()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    app()


if __name__ == "__main__":
    main()
