from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel


class EmailMessage(BaseModel):
    uid: int
    message_id: str
    from_name: str
    from_addr: str
    subject: str
    date: datetime
    text: str  # plain text (HTML converted when no text part)
    html: str = ""
    # Sent to a list (List-Unsubscribe / List-Id / Precedence: bulk): newsletters, digests,
    # notifications. Never a personal interview invite, unless it comes from a hiring system.
    bulk: bool = False


class EmailKind(StrEnum):
    APPLICATION_RECEIVED = "application_received"
    ASSESSMENT = "assessment"
    INTERVIEW = "interview"
    REJECTION = "rejection"
    OFFER = "offer"
    JOB_ALERT = "job_alert"
    OTHER = "other"


class Classification(BaseModel):
    kind: EmailKind
    company: str | None = None
    role: str | None = None
    confidence: float = 0.0  # 0..1
    evidence: str = ""  # the phrase that decided it
    method: str = "rules"  # rules | llm
