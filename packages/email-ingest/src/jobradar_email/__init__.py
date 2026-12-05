from .alerts import parse_alert
from .classify import classify, classify_rules, extract_company, looks_job_related
from .imap import ImapMailbox, parse_message
from .match import PROPOSED, Suggestion, match_application, suggest
from .models import Classification, EmailKind, EmailMessage
from .source import EmailAlertSource

__all__ = [
    "PROPOSED",
    "Classification",
    "EmailAlertSource",
    "EmailKind",
    "EmailMessage",
    "ImapMailbox",
    "Suggestion",
    "classify",
    "classify_rules",
    "extract_company",
    "looks_job_related",
    "match_application",
    "parse_alert",
    "parse_message",
    "suggest",
]
