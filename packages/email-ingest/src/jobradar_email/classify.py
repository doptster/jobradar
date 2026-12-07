"""Rule-based classifier for job-search emails, with an optional LLM fallback.

Rules are ordered by how decisive the outcome is (offer > rejection > interview >
assessment > received). Every result carries the phrase that decided it, so the UI
can show *why* a status change is being suggested.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from typing import Any

from jobradar_core.contracts import LLMMessage, LLMProvider
from jobradar_core.models import company_key

from .alerts import JOB_URL
from .models import Classification, EmailKind, EmailMessage

_I = re.IGNORECASE
ALERT_SENDERS = re.compile(
    r"jobalerts-noreply@linkedin\.com|jobs-listings@linkedin\.com|"
    r"jobs-noreply@linkedin\.com|@[a-z.]*jobstreet\.com|"
    r"@[a-z.]*seek\.com|@[a-z.]*indeed\.com|@[a-z.]*hiredly\.com|"
    r"@[a-z.]*glints\.com|@[a-z.]*mycareersfuture\.gov\.sg|@[a-z.]*nodeflair\.com",
    _I,
)
ALERT_SUBJECT = re.compile(
    r"\bjobs? (alert|for you|matching|you might)|new jobs?\b|"
    r"\bjob recommendations?\b|is hiring|are hiring",
    _I,
)

# Header-only screen: which emails are worth opening at all. Generous on purpose (a
# false "yes" only means the body is read locally and then ignored).
HIRING_SENDERS = re.compile(
    r"@([a-z0-9-]+\.)*(greenhouse(-mail)?\.io|lever\.co|ashbyhq\.com|myworkday(jobs|site)?\.com|"
    r"workday\.com|smartrecruiters\.com|successfactors\.(com|eu)|workable(mail)?\.com|"
    r"icims\.com|jobvite\.com|bamboohr\.com|teamtailor(-mail)?\.com|recruitee\.com|"
    r"personio\.(de|com)|breezy\.hr|jazzhr\.com|taleo\.net|hirevue\.com|codility\.com|"
    r"hackerrank\.com|testgorilla\.com|calendly\.com)$|"
    r"^(careers?|jobs?|recruit(ing|ment|er)?s?|talent|hr|hiring|people|ta)[-._+@]",
    _I,
)
JOB_SUBJECT = re.compile(
    r"\b(applica\w*|applied|applying|candida\w*|position|role|recruit\w*|hiring|"
    r"interview\w*|assessment|offer|opportunit\w*|jobs?|vacanc\w*|talent|careers?|"
    r"shortlist\w*|next steps?|unsuccessful|regret|headhunt\w*)\b",
    _I,
)


def looks_job_related(
    from_name: str, from_addr: str, subject: str, companies: Iterable[str] = ()
) -> bool:
    """From the sender and subject only: is this email worth downloading?"""
    if ALERT_SENDERS.search(from_addr) or HIRING_SENDERS.search(from_addr):
        return True
    if JOB_SUBJECT.search(subject):
        return True
    hay = re.sub(r"[^a-z0-9]", "", f"{from_name} {from_addr} {subject}".lower())
    for c in companies:
        k = re.sub(r"[^a-z0-9]", "", company_key(c))
        if len(k) >= 3 and k in hay:
            return True
    return False


RULES: list[tuple[EmailKind, float, re.Pattern[str]]] = [
    (
        EmailKind.OFFER,
        0.9,
        re.compile(
            r"pleased to (extend|offer)|offer letter|formal offer|extend (you )?an offer|"
            r"offer of employment|we('d| would) like to offer you",
            _I,
        ),
    ),
    (
        EmailKind.REJECTION,
        0.9,
        re.compile(
            r"unfortunately|not (to )?(be )?mov(e|ing) forward|decided to (pursue|proceed with) "
            r"other|will not be (progressing|proceeding|moving)|position has (been|now been) "
            r"filled|not (been )?selected|regret to inform|no longer (being )?considered|"
            r"decided not to proceed|other candidates whose",
            _I,
        ),
    ),
    (
        EmailKind.INTERVIEW,
        0.8,
        re.compile(
            r"\binterview\b|schedule (a|an|your) (call|chat|conversation|time)|your availability|"
            r"calendly\.com|goodtime\.io|book a (time|slot)|phone screen|meet the team|"
            r"next round|hiring manager (call|chat)",
            _I,
        ),
    ),
    (
        EmailKind.ASSESSMENT,
        0.8,
        re.compile(
            r"\bassessment\b|coding (challenge|test|exercise)|take[- ]home|hackerrank|codility|"
            r"codesignal|testgorilla|online test",
            _I,
        ),
    ),
    (
        EmailKind.APPLICATION_RECEIVED,
        0.85,
        re.compile(
            r"thank(s| you) for (applying|your application|your interest)|application "
            r"(has been )?(received|submitted)|we('ve| have) received your application|"
            r"application confirmation",
            _I,
        ),
    ),
]

_COMPANY_PATTERNS = [
    re.compile(
        r"(?:applying|application|interest) (?:to|at|with|for a role at) "
        r"([A-Z][\w&.'-]*(?:\s+[A-Z][\w&.'-]*){0,3})"
    ),
    re.compile(
        r"(?:role|position|opportunity) (?:at|with) ([A-Z][\w&.'-]*(?:\s+[A-Z][\w&.'-]*){0,3})"
    ),
    re.compile(r"(?:team at|join) ([A-Z][\w&.'-]*(?:\s+[A-Z][\w&.'-]*){0,2})"),
]
_ROLE = re.compile(
    r"(?:for|the) (?:the )?((?:[A-Z][\w+#/-]*\s){0,4}(?:Engineer|Developer|"
    r"Manager|Lead|Architect|Director|Head of [A-Z]\w+)(?:,? [A-Z][\w &-]+)?)"
)
_ATS_DOMAINS = {
    "greenhouse.io",
    "lever.co",
    "ashbyhq.com",
    "workday.com",
    "myworkday.com",
    "smartrecruiters.com",
    "icims.com",
    "gmail.com",
    "linkedin.com",
    "jobvite.com",
    "successfactors.com",
    "taleo.net",
    "breezy.hr",
    "bamboohr.com",
    "workable.com",
}
_GENERIC_NAMES = re.compile(
    r"\b(talent|recruit\w*|careers?|hiring|team|hr|people|jobs?|"
    r"no-?reply|notifications?|acquisition|via|at)\b",
    _I,
)


def extract_company(m: EmailMessage) -> str | None:
    for rx in _COMPANY_PATTERNS:
        if hit := rx.search(m.subject) or rx.search(m.text[:2000]):
            return hit.group(1).strip(" .,")
    if at := re.search(r"\b(?:at|@|from)\s+([A-Z][\w&.' -]+)$", m.from_name):
        return at.group(1).strip()  # "Jane at Acme Pay"
    name = _GENERIC_NAMES.sub(" ", m.from_name).strip(" -|,")
    if name and len(name) > 1:
        return re.sub(r"\s+", " ", name)
    domain = m.from_addr.split("@")[-1]
    base = ".".join(domain.split(".")[-2:])
    if base not in _ATS_DOMAINS:
        return domain.split(".")[-2].title() if "." in domain else None
    return None


def extract_role(m: EmailMessage) -> str | None:
    hit = _ROLE.search(m.subject) or _ROLE.search(m.text[:1500])
    return hit.group(1).strip(" ,.") if hit else None


def classify_rules(m: EmailMessage) -> Classification:
    if ALERT_SENDERS.search(m.from_addr) and (
        ALERT_SUBJECT.search(m.subject) or JOB_URL.search(m.html)
    ):
        return Classification(kind=EmailKind.JOB_ALERT, confidence=0.9, evidence=m.from_addr)
    if m.bulk and not HIRING_SENDERS.search(m.from_addr):
        # A newsletter about "interview tips" is not an interview: only mail written to you
        # (or sent by a hiring system such as Greenhouse or Calendly) moves the tracker.
        return Classification(kind=EmailKind.OTHER, evidence="sent to a mailing list")
    body = f"{m.subject}\n{m.text[:4000]}"
    for kind, conf, rx in RULES:
        if hit := rx.search(body):
            return Classification(
                kind=kind,
                company=extract_company(m),
                role=extract_role(m),
                confidence=conf,
                evidence=hit.group(0),
            )
    return Classification(kind=EmailKind.OTHER)


_JOBBY = re.compile(r"\b(application|applied|candidate|position|role|recruit|hiring)\b", _I)

SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["kind", "company", "role", "confidence"],
    "properties": {
        "kind": {"type": "string", "enum": [k.value for k in EmailKind]},
        "company": {"type": "string"},
        "role": {"type": "string"},
        "confidence": {"type": "number"},
    },
}


def classify(m: EmailMessage, llm: LLMProvider | None = None) -> Classification:
    """Rules first; ask the LLM only for job-related mail the rules can't place."""
    c = classify_rules(m)
    if c.kind is not EmailKind.OTHER or llm is None or not _JOBBY.search(m.subject + m.text[:800]):
        return c
    prompt = (
        f"Classify this email from a job search. Kinds: {', '.join(k.value for k in EmailKind)}."
        f" Use 'other' if unsure. Company and role may be ''.\n\nFrom: {m.from_name} "
        f"<{m.from_addr}>\nSubject: {m.subject}\n\n{m.text[:3000]}"
    )
    try:
        data = json.loads(
            llm.complete(
                [LLMMessage(role="user", content=prompt)], json_schema=SCHEMA, max_tokens=500
            )
        )
    except Exception:
        return c
    return Classification(
        kind=EmailKind(data["kind"]),
        company=data["company"] or None,
        role=data["role"] or None,
        confidence=min(float(data["confidence"]), 0.7),  # cap: model guess
        evidence="LLM classification",
        method="llm",
    )
