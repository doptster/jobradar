"""Secrets saved from the web app (e.g. the mailbox app password), encrypted at rest.

The key lives next to the data, not in the database or the repository:
$JOBRADAR_SECRET_KEY if set, else `<data dir>/secret.key` (created on first use, mode 600).
A secret set in the environment always wins over one saved here.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.orm import Session

from .repositories import DocumentRepo

EMAIL_PASSWORD = "email_password"


def _key_file() -> Path:
    return Path(os.environ.get("JOBRADAR_DATA_DIR", "data")) / "secret.key"


def _fernet() -> Fernet:
    if key := os.environ.get("JOBRADAR_SECRET_KEY"):
        return Fernet(key.encode())
    f = _key_file()
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as out:
            out.write(Fernet.generate_key())
    return Fernet(f.read_bytes().strip())


class SecretStore:
    def __init__(self, session: Session) -> None:
        self.docs = DocumentRepo(session)

    def _kind(self, name: str) -> str:
        return f"secret:{name}"

    def get(self, name: str) -> str | None:
        doc = self.docs.latest(self._kind(name)) or {}
        token = doc.get("token")
        if not token:
            return None
        try:
            return _fernet().decrypt(str(token).encode()).decode()
        except (InvalidToken, ValueError):
            return None  # key changed or lost: treat as not saved

    def set(self, name: str, value: str) -> None:
        self.docs.save(self._kind(name), {"token": _fernet().encrypt(value.encode()).decode()})

    def delete(self, name: str) -> None:
        self.docs.save(self._kind(name), {"token": None})


def email_password(cfg: Any, session: Session | None) -> str:
    """The mailbox password: from the environment, else the one saved in Settings."""
    if env := os.environ.get(cfg.email.password_env, ""):
        return env
    return (SecretStore(session).get(EMAIL_PASSWORD) if session is not None else None) or ""


def email_password_source(cfg: Any, session: Session) -> str | None:
    """Where the password comes from: "env", "saved" or None (not set)."""
    if os.environ.get(cfg.email.password_env):
        return "env"
    return "saved" if SecretStore(session).get(EMAIL_PASSWORD) else None
