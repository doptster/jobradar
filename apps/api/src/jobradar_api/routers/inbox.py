"""Email inbox: suggested tracker updates from your mailbox, which you accept or dismiss."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, HTTPException
from jobradar_orchestrator import accept_suggestion, dismiss_suggestion, sync_mailbox
from jobradar_orchestrator.email_sync import mailbox_from_config
from jobradar_storage import (
    EMAIL_PASSWORD,
    DocumentRepo,
    SecretStore,
    email_password,
    email_password_source,
)
from jobradar_storage.db import EmailEventRow
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..deps import ConfigDep, LLMDep, SessionDep
from .boards import refresh_boards

router = APIRouter(tags=["email"])


class InboxItem(BaseModel):
    id: int
    received_at: datetime
    sender: str
    subject: str
    kind: str
    company: str | None
    role: str | None
    application_id: str | None
    proposed_status: str | None
    reason: str | None
    confidence: float


class EmailStatus(BaseModel):
    enabled: bool
    configured: bool  # host + username + password env present
    username: str
    last_sync: str | None
    pending: int


@router.get("/inbox", response_model=list[InboxItem])
def inbox(s: SessionDep) -> list[InboxItem]:
    rows = s.scalars(
        select(EmailEventRow)
        .where(EmailEventRow.state == "pending")
        .order_by(EmailEventRow.received_at.desc())
    )
    return [InboxItem.model_validate(r, from_attributes=True) for r in rows]


@router.post("/inbox/{event_id}/accept")
def accept(event_id: int, s: SessionDep) -> dict[str, str]:
    try:
        return {"application_id": accept_suggestion(s, event_id)}
    except KeyError as e:
        raise HTTPException(404, "suggestion not found or already handled") from e


@router.post("/inbox/{event_id}/dismiss")
def dismiss(event_id: int, s: SessionDep) -> dict[str, str]:
    try:
        dismiss_suggestion(s, event_id)
    except KeyError as e:
        raise HTTPException(404, "suggestion not found") from e
    return {"status": "dismissed"}


@router.get("/email/status", response_model=EmailStatus)
def email_status(s: SessionDep, cfg: ConfigDep) -> EmailStatus:
    e = cfg.email
    ck = DocumentRepo(s).latest("email_checkpoint") or {}
    pending = len(list(s.scalars(select(EmailEventRow.id).where(EmailEventRow.state == "pending"))))
    return EmailStatus(
        enabled=e.enabled,
        configured=bool(e.host and e.username and email_password(cfg, s)),
        username=e.username,
        last_sync=ck.get("at"),
        pending=pending,
    )


class PasswordIn(BaseModel):
    password: str = Field(min_length=4, max_length=200)


@router.get("/email/password")
def password_status(s: SessionDep, cfg: ConfigDep) -> dict[str, object]:
    """Whether a mailbox password is set, and where from. Never returns the password."""
    return {"source": email_password_source(cfg, s), "env": cfg.email.password_env}


@router.put("/email/password")
def save_password(body: PasswordIn, s: SessionDep, cfg: ConfigDep) -> dict[str, object]:
    """Save the app password from Settings, encrypted. Write-only."""
    SecretStore(s).set(EMAIL_PASSWORD, body.password.strip())
    s.commit()
    return {"source": email_password_source(cfg, s), "env": cfg.email.password_env}


@router.delete("/email/password")
def remove_password(s: SessionDep, cfg: ConfigDep) -> dict[str, object]:
    SecretStore(s).delete(EMAIL_PASSWORD)
    s.commit()
    return {"source": email_password_source(cfg, s), "env": cfg.email.password_env}


@router.post("/email/test")
def email_test(s: SessionDep, cfg: ConfigDep) -> dict[str, object]:
    try:
        n = mailbox_from_config(cfg, s).test()
    except Exception as e:  # login failure, network, missing password
        detail = str(e) if isinstance(e, ValueError) else f"{type(e).__name__}: {e}"
        return {"ok": False, "error": ("Not connected: " + detail)[:300]}
    return {"ok": True, "messages": n}


@router.post("/email/sync")
def email_sync(
    s: SessionDep, cfg: ConfigDep, llm: LLMDep, bg: BackgroundTasks
) -> dict[str, object]:
    try:
        r = sync_mailbox(cfg, s, llm=llm)
    except Exception as e:
        raise HTTPException(400, f"{type(e).__name__}: {e}"[:300]) from e
    bg.add_task(refresh_boards)
    return r.__dict__
