"""Weekly digest: preview it, or send a test now."""

from __future__ import annotations

import os
from datetime import datetime

from fastapi import APIRouter
from jobradar_core.models import utcnow
from jobradar_orchestrator.digest import SendResult, gather, last_sent, send_digest
from jobradar_storage import email_password
from pydantic import BaseModel

from ..deps import ConfigDep, SessionDep

router = APIRouter(prefix="/notify", tags=["notify"])


class DigestOut(BaseModel):
    since: datetime
    last_sent: datetime | None
    subject: str
    text: str
    html: str
    empty: bool
    secret_set: bool  # the env var holding the app password / bot token is set
    secret_env: str


def _base_url() -> str:
    return os.environ.get("JOBRADAR_PUBLIC_URL", "")


@router.get("/digest", response_model=DigestOut)
def preview(s: SessionDep, cfg: ConfigDep) -> DigestOut:
    """What the next digest would say (nothing is sent)."""
    d = gather(cfg, s, utcnow(), _base_url())
    env = (
        cfg.notify.telegram_token_env
        if cfg.notify.channel == "telegram"
        else cfg.email.password_env
    )
    return DigestOut(
        secret_set=bool(os.environ.get(env))
        or (cfg.notify.channel != "telegram" and bool(email_password(cfg, s))),
        secret_env=env,
        since=d.since,
        last_sent=last_sent(s),
        subject=d.subject,
        text=d.text,
        html=d.html,
        empty=d.empty,
    )


@router.post("/test", response_model=SendResult)
def send_test(s: SessionDep, cfg: ConfigDep) -> SendResult:
    """Send the digest now, to check the settings. It doesn't count as this week's."""
    return send_digest(cfg, s, force=True, base_url=_base_url())
