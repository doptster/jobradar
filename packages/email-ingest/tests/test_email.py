import json
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage as StdEmail
from email.utils import format_datetime
from pathlib import Path
from typing import Any

import pytest
from jobradar_core.contracts import JobSource
from jobradar_core.models import Application, Country, Job, StatusTransition
from jobradar_core.models import ApplicationStatus as S
from jobradar_email import (
    EmailAlertSource,
    EmailKind,
    ImapMailbox,
    classify,
    classify_rules,
    parse_alert,
    parse_message,
    suggest,
)
from jobradar_llm.fake import FakeProvider

FX = Path(__file__).parent / "fixtures"
NOW = datetime.now(UTC)


def eml(
    frm: str,
    subject: str,
    text: str = "",
    html: str = "",
    days_ago: int = 0,
    headers: dict[str, str] | None = None,
) -> bytes:
    m = StdEmail()
    m["From"], m["To"], m["Subject"] = frm, "me@example.com", subject
    m["Date"] = format_datetime(NOW - timedelta(days=days_ago))
    m["Message-ID"] = f"<{abs(hash(subject))}@example.com>"
    for k, v in (headers or {}).items():
        m[k] = v
    if html and text:
        m.set_content(text)
        m.add_alternative(html, subtype="html")
    elif html:
        m.set_content(html, subtype="html")
    else:
        m.set_content(text)
    return bytes(m)


def msg(*a: str, **k: object):  # type: ignore[no-untyped-def]
    return parse_message(1, eml(*a, **k))  # type: ignore[arg-type]


CASES = [
    (
        "Acme Pay Talent <no-reply@greenhouse.io>",
        "Thank you for applying to Acme Pay",
        "Hi, thanks for your application for the Staff Software Engineer role.",
        EmailKind.APPLICATION_RECEIVED,
        "Acme Pay",
    ),
    (
        "Jane at Acme Pay <jane@acmepay.com>",
        "Interview invitation: Staff Software Engineer",
        "We'd love to schedule a call. Please pick a time: https://calendly.com/jane/30min",
        EmailKind.INTERVIEW,
        "Acme Pay",
    ),
    (
        "Beta Labs Recruiting <careers@betalabs.io>",
        "Your application to Beta Labs",
        "Thank you for your interest. Unfortunately, we have decided to move forward with other candidates.",
        EmailKind.REJECTION,
        "Beta Labs",
    ),
    (
        "Gamma Tech <hr@gammatech.com>",
        "Coding challenge for Gamma Tech",
        "Please complete the HackerRank assessment within 5 days.",
        EmailKind.ASSESSMENT,
        "Gamma Tech",
    ),
    (
        "Acme Pay <people@acmepay.com>",
        "Offer of employment",
        "We are pleased to extend an offer for the role of Staff Software Engineer.",
        EmailKind.OFFER,
        "Acme Pay",
    ),
    (
        "Newsletter <news@techdigest.com>",
        "This week in tech",
        "Ten things about Rust.",
        EmailKind.OTHER,
        None,
    ),
]


def test_rules_classify_and_extract_company() -> None:
    for frm, subj, text, kind, company in CASES:
        c = classify_rules(msg(frm, subj, text))
        assert c.kind is kind, subj
        if company:
            assert c.company == company, (subj, c.company)
            assert c.evidence


def test_rejection_beats_thank_you() -> None:
    c = classify_rules(
        msg(
            "x <x@betalabs.io>",
            "Update",
            "Thank you for applying. Unfortunately we will not be progressing.",
        )
    )
    assert c.kind is EmailKind.REJECTION


def test_linkedin_alert_parsing() -> None:
    m = msg(
        "LinkedIn Job Alerts <jobalerts-noreply@linkedin.com>",
        "30 new jobs for staff engineer",
        html=(FX / "linkedin_alert.html").read_text(encoding="utf-8"),
    )
    assert classify_rules(m).kind is EmailKind.JOB_ALERT
    jobs = parse_alert(m)
    assert [(j.title, j.company, j.location) for j in jobs] == [
        ("Staff Software Engineer, Payments", "Acme Pay", "Kuala Lumpur, Malaysia"),
        ("Head of Engineering", "Beta Labs", "Singapore (Hybrid)"),
        ("Engineering Manager - Platform", "Gamma Tech", "Malaysia (Remote)"),
    ]
    assert jobs[0].url == "https://www.linkedin.com/comm/jobs/view/4012345678/"  # tracking stripped
    assert jobs[0].country_hint is Country.MY and jobs[1].country_hint is Country.SG
    assert jobs[2].remote_hint is True and jobs[0].external_id == "linkedin:4012345678"


def test_linkedin_card_with_linked_company_line() -> None:
    # 2026 layout: the "Company · Location" and pay lines link to the job too.
    m = msg(
        "LinkedIn <jobs-noreply@linkedin.com>",
        "Acme Pay is hiring for a Payments role",
        html=(FX / "linkedin_recommended_2026.html").read_text(encoding="utf-8"),
    )
    jobs = parse_alert(m)
    assert [(j.title, j.company, j.location, j.country_hint) for j in jobs] == [
        ("Staff Software Engineer", "Acme Pay", "Singapore", Country.SG),
        (
            "Backend Engineer (Game Server)",
            "Beta Games",
            "Kuala Lumpur, Malaysia (On-site)",
            Country.MY,
        ),
        ("Lead Platform Engineer", "Gamma Air", "Malaysia (Remote)", Country.MY),
    ]
    assert jobs[0].salary_text == "SGD 12K-SGD 16K / month" and jobs[1].salary_text is None
    assert jobs[2].remote_hint is True
    assert [j.external_id for j in jobs] == [f"linkedin:430000000{n}" for n in (1, 2, 3)]
    assert all("@media" not in j.title and "LinkedIn" not in j.company for j in jobs)


UNSUB = {"List-Unsubscribe": "<https://example.com/unsub>"}


@pytest.mark.parametrize(
    ("frm", "subject", "text", "headers"),
    [
        # newsletters that mention interviews
        (
            "Tech Digest <digest@example-news.com>",
            "System design interview tips",
            "Ace your interview",
            UNSUB,
        ),
        (
            "Code Daily <hello@codedaily.example>",
            "Weekly picks",
            "Top interview questions this week",
            UNSUB,
        ),
        (
            "Career Blog <news@blog.example>",
            "Offer letter tips",
            "How to read an offer letter",
            {"Precedence": "bulk"},
        ),
        (
            "Forum <noreply@forum.example>",
            "Unfortunately, this thread was closed",
            "",
            {"List-Id": "<forum.example>"},
        ),
    ],
)
def test_bulk_mail_never_moves_the_tracker(
    frm: str, subject: str, text: str, headers: dict[str, str]
) -> None:
    m = msg(frm, subject, text, headers=headers)
    assert m.bulk
    c = classify_rules(m)
    assert c.kind is EmailKind.OTHER and c.evidence == "sent to a mailing list"


def test_bulk_mail_from_a_hiring_system_still_counts() -> None:
    # Calendly / Greenhouse mails can carry List-Unsubscribe; they're still about your interview.
    m = msg(
        "Jane via Calendly <notifications@calendly.com>",
        "New event: Interview with Acme Pay",
        "Your interview with Acme Pay is booked for Monday.",
        headers=UNSUB,
    )
    assert m.bulk and classify_rules(m).kind is EmailKind.INTERVIEW


def test_personal_interview_email_is_not_bulk() -> None:
    m = msg("Jane Tan <jane@acmepay.example>", "Interview", "We'd like to interview you next week.")
    assert not m.bulk and classify_rules(m).kind is EmailKind.INTERVIEW


def test_job_alerts_still_recognised_when_bulk() -> None:
    m = msg(
        "LinkedIn Job Alerts <jobalerts-noreply@linkedin.com>",
        "30 new jobs for staff engineer",
        html=(FX / "linkedin_alert.html").read_text(encoding="utf-8"),
        headers=UNSUB,
    )
    assert classify_rules(m).kind is EmailKind.JOB_ALERT


def test_jobstreet_alert_parsing() -> None:
    m = msg(
        "JobStreet <noreply@s.jobstreet.com>",
        "New jobs for lead engineer",
        html=(FX / "jobstreet_alert.html").read_text(encoding="utf-8"),
    )
    jobs = parse_alert(m)
    assert [(j.title, j.company) for j in jobs] == [
        ("Lead Backend Engineer", "Fintech Co Sdn Bhd"),
        ("Principal Engineer (Cloud)", "Delta Systems"),
    ]
    assert all(j.country_hint is Country.MY for j in jobs)
    # the pay line is kept for the normalizer (it becomes a listed salary: training data)
    assert jobs[0].salary_text == "RM 15,000 \u2013 RM 20,000 per month"
    assert jobs[0].location == "Kuala Lumpur" and jobs[1].salary_text is None


def _tracked() -> tuple[list[Application], dict[str, Job]]:
    acme = Job(
        title="Staff Software Engineer, Payments",
        company="ACME PAY SDN BHD",
        url="u1",
        country=Country.MY,
    )
    beta = Job(title="Head of Engineering", company="Beta Labs", url="u2", country=Country.SG)
    t0 = NOW - timedelta(days=10)
    apps = [
        Application(
            id="a1",
            job_fingerprint=acme.fingerprint,
            status=S.APPLIED,
            history=[StatusTransition(from_status=None, to_status=S.APPLIED, at=t0)],
        ),
        Application(
            id="a2",
            job_fingerprint=beta.fingerprint,
            status=S.INTERVIEWING,
            history=[StatusTransition(from_status=None, to_status=S.INTERVIEWING, at=t0)],
        ),
    ]
    return apps, {acme.fingerprint: acme, beta.fingerprint: beta}


def test_suggestions_match_and_never_auto_regress() -> None:
    apps, jobs = _tracked()
    interview = msg(CASES[1][0], CASES[1][1], CASES[1][2])
    s = suggest(interview, classify_rules(interview), apps, jobs)
    assert s and s.application_id == "a1" and s.proposed_status is S.INTERVIEWING
    assert "Acme Pay wants to interview you" in s.reason
    received = msg(CASES[0][0], CASES[0][1], CASES[0][2])
    assert suggest(received, classify_rules(received), apps, jobs) is None  # already applied
    reject = msg(CASES[2][0], CASES[2][1], CASES[2][2])
    s = suggest(reject, classify_rules(reject), apps, jobs)
    assert s and s.application_id == "a2" and s.proposed_status is S.REJECTED
    unknown = msg("Omega <hr@omega.ai>", "Interview with Omega", "Please share your availability.")
    s = suggest(unknown, classify_rules(unknown), apps, jobs)
    assert s and s.application_id is None and s.company == "Omega"  # offer to start tracking


def test_llm_fallback_only_for_job_related_unknowns() -> None:
    llm = FakeProvider(
        responses={
            "Classify": json.dumps(
                {"kind": "interview", "company": "Zeta", "role": "", "confidence": 0.95}
            )
        }
    )
    vague = msg("Sam <sam@zeta.io>", "Quick chat about the role?", "Are you free Thursday?")
    c = classify(vague, llm)
    assert c.kind is EmailKind.INTERVIEW and c.method == "llm" and c.confidence == 0.7
    news = msg(*CASES[5][:3])
    assert classify(news, llm).kind is EmailKind.OTHER and not llm.calls[1:]


class FakeIMAP:
    def __init__(self, messages: dict[int, bytes]) -> None:
        self.messages, self.selected_readonly = messages, None
        self.header_fetches, self.bodies = 0, 0

    def login(self, u: str, p: str) -> tuple[str, list[bytes]]:
        return "OK", [b""]

    def select(self, folder: str, readonly: bool = False) -> tuple[str, list[bytes]]:
        self.selected_readonly = readonly
        return "OK", [str(len(self.messages)).encode()]

    def uid(self, cmd: str, *args: object) -> tuple[str, list[object]]:
        if cmd == "SEARCH":
            return "OK", [" ".join(map(str, self.messages)).encode()]
        a = args
        if "HEADER.FIELDS" in str(a[1]):  # sender + subject only; UID after the literal
            out: list[object] = []
            for u in str(a[0]).split(","):
                head = self.messages[int(u)].replace(b"\r\n", b"\n").split(b"\n\n")[0]
                keep = b"\n".join(
                    x for x in head.split(b"\n") if x.lower().startswith((b"from:", b"subject:"))
                )
                out += [
                    (b"1 (BODY[HEADER.FIELDS (FROM SUBJECT)] {9}", keep + b"\n\n"),
                    f" UID {u})".encode(),
                ]
            self.header_fetches += 1
            return "OK", out
        self.bodies += 1
        uid = int(str(args[0]))
        return "OK", [(b"1 (BODY[] {n}", self.messages[uid]), b")"]

    def logout(self) -> None:
        pass


def test_imap_read_only_and_checkpoint() -> None:
    fake = FakeIMAP({5: eml(*CASES[0][:3]), 9: eml(*CASES[1][:3])})
    box = ImapMailbox("imap.example.com", "me", "pw", connect=lambda h, p: fake)  # type: ignore[arg-type,return-value]
    assert box.test() == 2 and fake.selected_readonly is True
    msgs = box.fetch(since_uid=5)
    assert [m.uid for m in msgs] == [9] and msgs[0].subject.startswith("Interview")


def test_alert_source_contract() -> None:
    alert = eml(
        "LinkedIn <jobalerts-noreply@linkedin.com>",
        "New jobs for you",
        html=(FX / "linkedin_alert.html").read_text(encoding="utf-8"),
    )
    fake = FakeIMAP({1: alert, 2: eml(*CASES[5][:3])})
    src = EmailAlertSource(mailbox=ImapMailbox("h", "u", "p", connect=lambda h, p: fake))  # type: ignore[arg-type,return-value]
    assert isinstance(src, JobSource)
    from jobradar_core.models import SearchQuery

    assert len(list(src.search(SearchQuery(title="x", country=Country.MY)))) == 3


@pytest.mark.parametrize(
    ("sender", "subject", "fixture", "expected", "site"),
    [
        (
            "NodeFlair <hello@mail.nodeflair.com>",
            "New jobs matching staff engineer",
            "nodeflair_alert.html",
            [
                ("Staff Backend Engineer", "Acme Pay", Country.SG, "SGD 11,000"),
                ("Lead Platform Engineer", "Beta Labs", Country.MY, None),
            ],
            "nodeflair",
        ),
        (
            "MyCareersFuture <noreply@mycareersfuture.gov.sg>",
            "New jobs for your saved search",
            "mcf_alert.html",
            [
                ("Engineering Manager", "GAMMA TECH PTE. LTD.", Country.SG, "$12,000"),
                ("Principal Software Engineer", "DELTA SYSTEMS PTE. LTD.", Country.SG, None),
            ],
            "mycareersfuture",
        ),
        (
            "Indeed <alert@indeed.com>",
            "Engineering manager jobs in Malaysia",
            "indeed_alert.html",
            [
                ("Senior Engineering Manager", "Epsilon Bhd", Country.MY, "RM 20,000"),
                ("Tech Lead (Remote)", "Zeta Digital", Country.MY, None),
            ],
            "indeed",
        ),
        (
            "Glints <no-reply@glints.com>",
            "Jobs for you",
            "glints_alert.html",
            [
                ("Head of Engineering", "Theta Commerce Sdn Bhd", Country.MY, "MYR 25,000"),
                ("Lead Engineer", "Iota Labs", Country.MY, None),
            ],
            "glints",
        ),
        (
            "Hiredly <jobs@hiredly.com>",
            "Jobs picked for you",
            "hiredly_alert.html",
            [
                ("Staff Engineer", "Kappa Solutions", Country.MY, "RM 14,000"),
                ("Engineering Lead", "Lambda Group", Country.MY, None),
            ],
            "hiredly",
        ),
    ],
)
def test_more_alert_senders(
    sender: str, subject: str, fixture: str, expected: list[tuple[Any, ...]], site: str
) -> None:
    m = msg(sender, subject, html=(FX / fixture).read_text(encoding="utf-8"))
    assert classify_rules(m).kind is EmailKind.JOB_ALERT
    jobs = parse_alert(m)
    got = [
        (j.title, j.company, j.country_hint, (j.salary_text or "")[: len(e[3] or "")] or None)
        for j, e in zip(jobs, expected, strict=False)
    ]
    assert got == expected
    assert all(j.external_id.startswith(f"{site}:") for j in jobs)
    assert all("utm_" not in j.url and "tk=" not in j.url for j in jobs)


def test_indeed_alert_urls_keep_only_the_job_key() -> None:
    m = msg(
        "Indeed <alert@indeed.com>",
        "jobs",
        html=(FX / "indeed_alert.html").read_text(encoding="utf-8"),
    )
    assert [j.url for j in parse_alert(m)] == [
        "https://malaysia.indeed.com/viewjob?jk=1a2b3c4d5e6f7a8b",
        "https://malaysia.indeed.com/viewjob?jk=9f8e7d6c5b4a3921",
    ]


@pytest.mark.parametrize(
    ("sender", "subject", "companies", "expected"),
    [
        ("LinkedIn <jobalerts-noreply@linkedin.com>", "Lead Engineer jobs in KL", (), True),
        ("Acme <no-reply@greenhouse.io>", "Thanks!", (), True),  # hiring system
        ("Acme <no-reply@us.greenhouse-mail.io>", "Update", (), True),
        ("Acme Careers <careers@acme.com>", "Hello", (), True),  # careers@ mailbox
        ("Jane Tan <jane@zeta.io>", "Next steps for the Staff role", (), True),
        ("Jane Tan <jane@zeta.io>", "Interview availability", (), True),
        ("Jane Tan <jane@zeta.io>", "Catch up Thursday", ["Zeta Pte. Ltd."], True),  # applied there
        ("Mum <mum@gmail.com>", "Dinner on Sunday?", ["Zeta Pte. Ltd."], False),
        ("Bank <alerts@mybank.com>", "Your statement is ready", (), False),
        ("Shop <news@shop.com>", "Weekend sale", (), False),
    ],
)
def test_looks_job_related(
    sender: str, subject: str, companies: tuple[str, ...], expected: bool
) -> None:
    from email.utils import parseaddr

    from jobradar_email import looks_job_related

    name, addr = parseaddr(sender)
    assert looks_job_related(name, addr.lower(), subject, companies) is expected


def test_header_first_fetch_never_downloads_private_mail() -> None:
    from jobradar_email.imap import _headers

    private = eml("Mum <mum@gmail.com>", "Dinner on Sunday?", "See you at 7")
    invite = eml(*CASES[1][:3])
    fake = FakeIMAP({3: private, 4: invite})
    box = ImapMailbox("h", "u", "p", connect=lambda h, p: fake)  # type: ignore[arg-type,return-value]
    from jobradar_email import looks_job_related

    msgs = box.fetch(wanted=lambda n, a, s: looks_job_related(n, a, s))
    assert [m.uid for m in msgs] == [4] and fake.bodies == 1 and fake.header_fetches == 1
    assert (box.checked, box.last_uid) == (2, 4)  # the checkpoint moves past the skipped one
    # servers differ on where the UID goes: before the header literal works too
    heads = _headers(
        [
            (
                b"1 (UID 7 BODY[HEADER.FIELDS (FROM SUBJECT)] {40}",
                b"From: A <a@b.co>\r\nSubject: Hi\r\n\r\n",
            ),
            b")",
        ]
    )
    assert heads == {7: ("A", "a@b.co", "Hi")}


def test_gmail_app_password_spaces_are_ignored() -> None:
    assert ImapMailbox("imap.gmail.com", "me", "abcd efgh ijkl mnop").password == "abcdefghijklmnop"
    assert ImapMailbox("imap.example.com", "me", "pass word").password == "pass word"
