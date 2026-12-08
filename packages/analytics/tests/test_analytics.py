from datetime import UTC, datetime, timedelta

from jobradar_analytics import (
    HeuristicResponsePredictor,
    LearnedResponsePredictor,
    market_report,
    personal_report,
)
from jobradar_core.contracts import ResponsePredictor
from jobradar_core.models import (
    Application,
    Country,
    FitScore,
    Job,
    Level,
    SalaryRange,
    StatusTransition,
)
from jobradar_core.models import (
    ApplicationStatus as S,
)

NOW = datetime(2026, 11, 29, tzinfo=UTC)


def job(i: int, days_ago: int, **kw: object) -> Job:
    base: dict[str, object] = dict(
        title=f"Engineer {i}",
        company=f"Co{i % 3}",
        url=f"u{i}",
        country=Country.SG,
        level=Level.STAFF,
        posted_at=NOW - timedelta(days=days_ago),
        sources=["greenhouse:x"],
    )
    return Job.model_validate(base | kw)


def test_market_report() -> None:
    jobs = [
        job(
            i,
            i,
            skills=["kafka"] if i < 10 else ["java"],
            salary=SalaryRange(currency="MYR", min=20000 + i * 100, max=30000 + i * 100),
        )
        for i in range(40)
    ]
    r = market_report(jobs, now=NOW, window=14)
    assert r.total_active == 40 and r.by_country == {"SG": 40}
    kafka = next(s for s in r.skills if s.skill == "kafka")
    assert kafka.recent == 10 and kafka.previous == 0
    java = next(s for s in r.skills if s.skill == "java")
    assert java.recent == 5 and java.previous == 14  # days 10-14 vs 15-28
    assert r.salary_bands[0].key == "SG · staff" and r.salary_bands[0].n == 40
    assert sum(sum(w.counts.values()) for w in r.weekly) == 40
    assert r.companies[0].new_postings >= 4


def _app(i: int, path: list[S], days_ago: int = 30) -> Application:
    t0 = NOW - timedelta(days=days_ago)
    hist = [StatusTransition(from_status=None, to_status=S.SAVED, at=t0)]
    for k, st in enumerate(path):
        hist.append(
            StatusTransition(
                from_status=hist[-1].to_status, to_status=st, at=t0 + timedelta(days=k * 3 + 1)
            )
        )
    return Application(
        id=f"a{i}", job_fingerprint=job(i, 5).fingerprint, status=hist[-1].to_status, history=hist
    )


def test_personal_report_funnel_rates_and_stale() -> None:
    apps = [
        _app(0, [S.APPLIED, S.SCREENING, S.INTERVIEWING, S.OFFER]),
        _app(1, [S.APPLIED, S.REJECTED]),
        _app(2, [S.APPLIED]),  # stale (30 days)
        _app(3, []),
    ]
    jobs = {job(i, 5).fingerprint: job(i, 5) for i in range(4)}
    r = personal_report(apps, jobs, now=NOW)
    assert r.funnel["saved"] == 4 and r.funnel["applied"] == 3 and r.funnel["offer"] == 1
    assert r.response_rate == round(1 / 3, 3)
    assert r.by_level[0].key == "staff" and r.by_level[0].applied == 3
    assert r.median_days_to_response == 3.0
    assert [s.application_id for s in r.stale] == ["a2"]


def test_heuristic_predictor_orders_sensibly() -> None:
    p = HeuristicResponsePredictor()
    assert isinstance(p, ResponsePredictor)
    fresh_good = p.predict(job(1, 1), FitScore(score=90, impl="x"))
    stale_bad = p.predict(job(1, 50, sources=["mycareersfuture:1"]), FitScore(score=30, impl="x"))
    assert 0 < stale_bad < fresh_good < 1


def test_learned_predictor_falls_back_then_learns() -> None:
    p = LearnedResponsePredictor(min_outcomes=20)
    p.fit([])
    assert p.model is None and p.predict(job(1, 1), None) == HeuristicResponsePredictor().predict(
        job(1, 1), None
    )
    hist = []
    for i in range(40):
        good = i % 2 == 0
        path = [S.APPLIED, S.SCREENING] if good else [S.APPLIED, S.REJECTED]
        hist.append((_app(i, path), job(i, 5), FitScore(score=85 if good else 35, impl="x")))
    p.fit(hist)
    assert p.model is not None
    assert p.predict(job(1, 5), FitScore(score=85, impl="x")) > p.predict(
        job(1, 5), FitScore(score=35, impl="x")
    )


def test_top_picks_strict_rules() -> None:
    from jobradar_analytics import top_picks
    from jobradar_core.config import SearchPrefs

    prefs = SearchPrefs.model_validate(
        {
            "titles": ["Lead Engineer"],
            "levels": ["staff", "lead"],
            "regions": [{"country": "SG"}],
            "salary": {"currency": "MYR", "min_monthly": 20000},
        }
    )
    now = datetime.now(UTC)

    def j(i: int, **kw: object) -> Job:
        return job(i, 2, posted_at=now - timedelta(days=kw.pop("age", 2)), **kw)  # type: ignore[arg-type]

    rows = [
        (
            j(1, salary=SalaryRange(currency="MYR", min=20000, max=26000)),
            FitScore(score=92, impl="x", chance=0.3),
        ),  # pick
        (j(2), FitScore(score=74, impl="x")),  # fit too low (default bar 75)
        (j(3, level=Level.JUNIOR), FitScore(score=95, impl="x")),  # wrong level
        (j(4, age=40), FitScore(score=95, impl="x")),  # stale
        (
            j(5, salary=SalaryRange(currency="MYR", min=9000, max=12000)),
            FitScore(score=95, impl="x"),
        ),
        (j(6), FitScore(score=88, impl="x")),  # tracked
        (j(7), FitScore(score=85, impl="x")),  # unknown pay: only if you allow it
    ]
    picks = top_picks(rows, prefs, tracked={rows[5][0].fingerprint})
    assert [p.fingerprint for p in picks] == [rows[0][0].fingerprint]
    lenient = prefs.model_copy(deep=True)
    lenient.top_picks.require_salary = False
    picks = top_picks(rows, lenient, tracked={rows[5][0].fingerprint})
    assert [p.fingerprint for p in picks] == [rows[0][0].fingerprint, rows[6][0].fingerprint]
    # a floor typed in SGD is converted: SGD 8,500 ≈ MYR 27.8k > the 26k max
    sgd = prefs.model_copy(deep=True)
    sgd.salary.min_monthly, sgd.salary.min_currency = 8500, "SGD"
    assert top_picks(rows, sgd, tracked=set()) == []
    assert "30% interview chance" in picks[0].why
    assert top_picks(rows[1:5], prefs, tracked=set()) == []  # never relaxes the bar
    # a rough estimate from another market's pay counts as unknown pay, not "below the floor"
    rough = SalaryRange(currency="MYR", min=9000, max=12000, source="estimated")
    rough = rough.model_copy(update={"derived_from": "SG", "derived_ratio": 0.4})
    derived = [(j(8, salary_estimate=rough), FitScore(score=90, impl="x"))]
    assert top_picks(derived, prefs, tracked=set()) == []  # unknown pay needs require_salary off
    assert [p.fingerprint for p in top_picks(derived, lenient, tracked=set())] == [
        derived[0][0].fingerprint
    ]


def test_coverage_counts_unique_sources_and_alert_misses() -> None:
    from jobradar_analytics import coverage

    a = job(1, 1).model_copy(update={"sources": ["greenhouse:x:1", "mycareersfuture:9"]})
    b = job(2, 1).model_copy(update={"sources": ["email_alerts:li:2"]})
    c = job(3, 1).model_copy(update={"sources": ["email_alerts:li:3", "greenhouse:x:3"]})
    d = job(4, 1).model_copy(update={"sources": ["greenhouse:x:4"], "active": False})
    cov = coverage([a, b, c, d])
    rows = {r.source: r for r in cov.sources}
    assert cov.total == 3 and cov.multi_source == 2
    assert rows["greenhouse"].jobs == 2 and rows["greenhouse"].only_here == 0
    assert rows["email_alerts"].only_here == 1 and cov.alerts_missed_by_crawl == 0.5


def test_resume_gaps_counts_what_top_jobs_ask_for() -> None:
    from jobradar_analytics import resume_gaps

    def fit(
        score: float, demands: list[dict], gaps: list[str], hidden: str | None = None
    ) -> FitScore:
        return FitScore(score=score, impl="x", role={"demands": demands}, gaps=gaps, hidden=hidden)

    hire = {
        "label": "hiring and growing teams",
        "jd_line": "Hire and grow a team of 8",
        "resume_line": None,
    }
    arch = {
        "label": "architecture",
        "jd_line": "Own the architecture",
        "resume_line": "Architected X",
    }
    scored = [
        (job(1, 2), fit(90, [hire, arch], ["kubernetes", "react"])),
        (job(2, 2), fit(85, [hire], ["kubernetes", "8+ years of experience (you have 6)"])),
        (job(3, 2), fit(80, [], ["kubernetes"])),
        (
            job(4, 2),
            fit(99, [hire], ["go"], hidden="QA / test (hidden in Tuning)"),
        ),  # hidden: skipped
    ]
    resume = (
        "Alex\nLed a squad of 4 engineers building payment services\nRan Kubernetes clusters? no"
    )
    g = resume_gaps(scored, resume)
    assert g.jobs == 3
    rows = {(r.kind, r.label): r for r in g.rows}
    assert rows[("responsibility", "hiring and growing teams")].count == 2
    assert ("responsibility", "architecture") not in rows  # the resume shows it
    k8s = rows[("skill", "kubernetes")]
    assert k8s.count == 3 and k8s.of == 3 and k8s.resume_line and "Kubernetes" in k8s.resume_line
    assert ("skill", "go") not in rows and not any("years" in r.label for r in g.rows)
    hire_row = rows[("responsibility", "hiring and growing teams")]
    assert hire_row.resume_line and "squad" in hire_row.resume_line


def test_whats_new_closed_and_salaries() -> None:
    from datetime import UTC, datetime, timedelta

    from jobradar_analytics import closed_saved, salary_changes
    from jobradar_core.models import Application, ApplicationStatus, Job, SalaryRange

    since = datetime(2026, 12, 1, tzinfo=UTC)
    after, before = since + timedelta(days=1), since - timedelta(days=1)
    closed = Job(title="A", company="Acme", url="u", active=False, closed_at=after)
    old_closed = Job(title="B", company="Acme", url="u", active=False, closed_at=before)
    open_ = Job(
        title="C",
        company="Beta",
        url="u",
        salary=SalaryRange(currency="SGD", min=15000, max=18000),
        salary_changed_at=after,
    )
    jobs = {j.fingerprint: j for j in (closed, old_closed, open_)}
    apps = [
        Application(id="1", job_fingerprint=closed.fingerprint, status=ApplicationStatus.APPLIED),
        Application(id="2", job_fingerprint=old_closed.fingerprint),
        Application(id="3", job_fingerprint=open_.fingerprint),
    ]
    assert [r.title for r in closed_saved(apps, jobs, since)] == ["A"]
    rejected = [apps[0].model_copy(update={"status": ApplicationStatus.REJECTED})]
    assert closed_saved(rejected, jobs, since) == []
    ch = salary_changes(list(jobs.values()), since)
    assert [(c.title, c.before, c.after and c.after.min) for c in ch] == [("C", None, 15000)]
    # naive timestamps (SQLite) count as UTC
    naive = since.replace(tzinfo=None)
    assert len(salary_changes(list(jobs.values()), naive)) == 1


def test_what_gets_replies_compares_only_big_enough_groups() -> None:
    from jobradar_analytics.personal import MIN_GROUP, UNKNOWN, what_gets_replies

    # 6 tailored (4 replies, 2 interviews), 5 not tailored (1 reply), 2 from before tracking
    apps, snaps = [], {}
    for i in range(6):
        path = (
            [S.APPLIED, S.SCREENING] + ([S.INTERVIEWING] if i < 2 else []) if i < 4 else [S.APPLIED]
        )
        apps.append(_app(i, path))
        snaps[f"a{i}"] = {"tailored": True, "cover_letter": i < 2, "level": "staff"}
    for i in range(6, 11):
        apps.append(_app(i, [S.APPLIED, S.SCREENING] if i == 6 else [S.APPLIED, S.REJECTED]))
        snaps[f"a{i}"] = {"tailored": False, "cover_letter": False, "level": "staff"}
    apps += [
        _app(11, [S.APPLIED]),
        _app(12, [S.APPLIED, S.SCREENING]),
        _app(13, []),
    ]  # 13: not applied
    dims = {d.key: d for d in what_gets_replies(apps, snaps)}
    t = dims["tailored"]
    assert t.comparable and [g.key for g in t.groups] == ["Tailored", "Not tailored", UNKNOWN]
    tail = t.groups[0]
    assert (tail.applied, tail.replied, tail.interviewed) == (6, 4, 2)
    assert tail.reply_rate == round(4 / 6, 3) and "Tailored (67% of 6)" in t.note
    letter = dims["cover_letter"]  # 2 with a letter: too few
    assert not letter.comparable and f"{MIN_GROUP}+" in letter.note
    assert not dims["level"].comparable and dims["level"].note == "Only one group so far."
    r = personal_report(apps, {}, now=NOW, applied_with=snaps)
    assert r.what_gets_replies[0].key == "tailored"
