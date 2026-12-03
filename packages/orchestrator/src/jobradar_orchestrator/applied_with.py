"""What you applied with: a snapshot taken the first time an application reaches Applied
(or later), so "which resume works" can be answered once there are enough replies."""

from __future__ import annotations

from typing import Any

from jobradar_career_match.specialty import job_specialty
from jobradar_core.models import ApplicationStatus as S
from jobradar_storage import DocumentRepo, JobRepo
from sqlalchemy.orm import Session

KIND = "applied_with"
SUBMITTED = {S.APPLIED, S.SCREENING, S.INTERVIEWING, S.OFFER, S.ACCEPTED, S.REJECTED, S.GHOSTED}


def record_applied_with(s: Session, app_id: str, fingerprint: str) -> dict[str, Any] | None:
    """Save the snapshot once per application; returns it, or None if it already existed."""
    docs = DocumentRepo(s)
    if docs.latest(KIND, app_id) is not None:
        return None
    job = JobRepo(s).get(fingerprint)
    resume = docs.latest_row("resume")
    snap: dict[str, Any] = {
        # resume version: the upload it was (its date), so a new upload starts a new group
        "resume": f"Resume of {resume[1]:%d %b %Y}" if resume else None,
        "tailored": docs.latest("tailored_resume", fingerprint) is not None,
        "cover_letter": bool((docs.latest("apply_pack", fingerprint) or {}).get("cover_letter")),
        "title_family": job.title_family if job else None,
        "level": job.level.value if job else None,
        "specialty": job_specialty(job.title, job.description).primary if job else None,
        "source": (job.sources[0].split(":")[0] if job and job.sources else None),
    }
    docs.save(KIND, snap, job_fingerprint=app_id)
    return snap


def applied_with_all(s: Session) -> dict[str, dict[str, Any]]:
    """Snapshot per application id."""
    return DocumentRepo(s).latest_each_keyed(KIND)
