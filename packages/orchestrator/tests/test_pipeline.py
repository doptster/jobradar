"""Pipeline test with in-memory fake plugins: proves stages are swappable via registry."""

from collections.abc import Iterable
from pathlib import Path
from typing import ClassVar

import pytest
import respx
from jobradar_core import registry
from jobradar_core.config import AppConfig, ModuleChoice
from jobradar_core.contracts import TitleInfo
from jobradar_core.events import EventBus, JobDiscovered
from jobradar_core.models import (
    Country,
    FitScore,
    Job,
    Level,
    RawJob,
    SalaryRange,
    SalarySource,
    SearchQuery,
    Track,
)
from jobradar_orchestrator import CrawlPipeline
from jobradar_storage import JobRepo, make_engine, make_session_factory
from jobradar_storage.migrate import upgrade
from sqlalchemy.orm import Session


class FakeExpander:
    name, version = "fake", "1"

    def expand(self, seeds: list[str], levels: list[Level]) -> list[str]:
        return [*seeds, "Staff Engineer"]

    def classify(self, title: str, description: str = "") -> TitleInfo:
        t = title.lower()
        level = Level.STAFF if "staff" in t else Level.LEAD if "lead" in t else Level.UNKNOWN
        fam = "swe" if "engineer" in t else None
        return TitleInfo(family=fam, level=level, track=Track.IC)


class FakeNormalizer:
    name, version = "fake", "1"

    def __init__(self, **options: object) -> None:  # receives currency from config
        self.options = options

    def normalize(self, r: RawJob) -> Job:
        return Job(
            title=r.title,
            company=r.company,
            url=r.url,
            country=r.country_hint or Country.OTHER,
            description=r.description,
            sources=[f"{r.source}:{r.external_id}"],
        )


class FakeDeduper:
    name, version = "fake", "1"

    def dedupe(self, incoming: list[Job], existing: dict[str, Job]) -> list[Job]:
        return list({j.fingerprint: j for j in incoming}.values())


class FakeSkills:
    name, version = "fake", "1"

    def extract(self, text: str) -> list[str]:
        return ["python"] if "python" in text.lower() else []


class FakeScorer:
    name, version = "fake", "1"

    def score(self, profile: object, prefs: object, job: Job) -> "FitScore":
        return FitScore(score=80 if job.level is Level.STAFF else 40, impl="fake@1")


class FakeSource:
    name, version, supports_query = "fakeboard", "1", False
    calls = 0

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail

    def search(self, query: SearchQuery) -> Iterable[RawJob]:
        FakeSource.calls += 1
        if self.fail:
            raise RuntimeError("boom")
        mk = lambda i, t, c: RawJob(  # noqa: E731
            source=self.name,
            external_id=i,
            url=f"https://x/{i}",
            title=t,
            company="Acme",
            country_hint=c,
            description="python",
        )
        return [
            mk("1", "Staff Engineer", Country.SG),
            mk("2", "Lead Engineer", Country.MY),
            mk("3", "Staff Engineer", Country.OTHER),  # wrong region
            mk("4", "Product Designer", Country.SG),  # wrong family
            mk("5", "Software Engineer Intern", Country.SG),  # excluded keyword
        ]


@pytest.fixture(autouse=True)
def plugins() -> None:
    for kind, f in [
        ("title_expander", FakeExpander),
        ("normalizer", FakeNormalizer),
        ("deduper", FakeDeduper),
        ("skill_extractor", FakeSkills),
        ("sources", FakeSource),
        ("fit_scorer", FakeScorer),
    ]:
        registry.register(kind, "fake" if kind != "sources" else "fakeboard", f)


def _cfg(**source_opts: object) -> AppConfig:
    fake = {"impl": "fake"}
    return AppConfig.model_validate(
        {
            "search": {
                "titles": ["Lead Engineer"],
                "levels": ["lead", "staff"],
                "regions": [{"country": "MY"}, {"country": "SG", "remote": False}],
                "exclude_keywords": ["intern"],
            },
            "sources": {"fakeboard": {"enabled": True, **source_opts}},
            "modules": {
                k: fake for k in ["title_expander", "normalizer", "deduper", "skill_extractor"]
            }
            | {"salary_estimator": {"impl": "none"}, "fit_scorer": {"impl": "fake"}},
        }
    )


@pytest.fixture()
def session(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Session:
    url = f"sqlite:///{tmp_path}/p.db"
    monkeypatch.setenv("JOBRADAR_DB", url)
    upgrade()
    return make_session_factory(make_engine(url))()


def test_run_filters_enriches_and_stores(session: Session) -> None:
    bus, events = EventBus(), []
    bus.subscribe(JobDiscovered, events.append)
    FakeSource.calls = 0
    res = CrawlPipeline(_cfg(), session, bus).run()
    assert FakeSource.calls == 1  # full-board source is queried once, filtered locally
    assert (res.fetched, res.kept, res.discovered) == (5, 2, 2)
    jobs, _ = JobRepo(session).search(__import__("jobradar_storage").repositories.JobFilter())
    assert {(j.title, j.level, tuple(j.skills)) for j in jobs} == {
        ("Staff Engineer", Level.STAFF, ("python",)),
        ("Lead Engineer", Level.LEAD, ("python",)),
    }
    assert len(events) == 2 and res.scored == 2
    from jobradar_storage import JobFilter

    top = JobRepo(session).search_scored(JobFilter(fit_impl="fake@1", sort="fit"))[0][0]
    assert top.job.title == "Staff Engineer" and top.fit and top.fit.score == 80

    res2 = CrawlPipeline(_cfg(), session, bus).run()
    assert (res2.discovered, res2.updated) == (0, 2)


def test_failing_source_is_isolated_and_does_not_expire(session: Session) -> None:
    CrawlPipeline(_cfg(), session).run()
    res = CrawlPipeline(_cfg(fail=True), session).run()
    assert "fakeboard" in res.errors and res.deactivated == 0


class FakeSalary:
    name, version = "fake", "1"
    trained_on = 0

    def fit(self, labelled: list[Job]) -> None:
        FakeSalary.trained_on = len(labelled)

    def estimate(self, job: Job, currency: str) -> "SalaryRange":
        return SalaryRange(currency=currency, min=1, max=2, source=SalarySource.ESTIMATED)


def test_salary_estimates_fill_gaps(session: Session) -> None:
    registry.register("salary_estimator", "fake", FakeSalary)
    cfg = _cfg()
    cfg.modules.salary_estimator = ModuleChoice(impl="fake")
    CrawlPipeline(cfg, session).run()
    jobs, _ = JobRepo(session).search(__import__("jobradar_storage").JobFilter())
    assert jobs and all(j.salary_estimate and j.salary_estimate.source == "estimated" for j in jobs)
    sg = next(j for j in jobs if j.country is Country.SG)
    assert sg.salary_estimate and sg.salary_estimate.local_currency == "SGD"
    assert (
        sg.salary_estimate.local_max is not None and sg.salary_estimate.local_max < 2
    )  # MYR 2 -> SGD


# ---- jobs you add yourself, and why the crawl missed them ----


def test_why_not_reasons_match_wanted(session: Session) -> None:
    pipe = CrawlPipeline(_cfg(), session)
    raws = list(FakeSource().search(None))  # type: ignore[arg-type]
    jobs = [pipe.enrich(pipe.normalizer.normalize(r)) for r in raws]
    reasons = {j.title + "|" + j.country.value: pipe.why_not(j) for j in jobs}
    assert all(pipe.wanted(j) == (not pipe.why_not(j)) for j in jobs)
    assert reasons["Staff Engineer|OTHER"] == [("country", "OTHER")]
    assert reasons["Product Designer|SG"][0][0] == "family"
    assert reasons["Software Engineer Intern|SG"] == [("keyword", "intern")]


def test_manual_job_from_a_recruiter_dm_is_scored_and_explained(session: Session) -> None:
    from jobradar_orchestrator.manual import diagnose, manual_raw, parse_text

    text = (Path(__file__).parent / "fixtures" / "recruiter_head_of_eng.txt").read_text(
        encoding="utf-8"
    )
    guess = parse_text(text)
    assert (guess.title, guess.country, guess.company) == ("Head of Engineering", Country.MY, "")
    cfg = _cfg()
    pipe = CrawlPipeline(cfg, session)
    raw = manual_raw(
        title=guess.title,
        description=text,
        url="https://www.linkedin.com/jobs/view/4495816841/",
        location=guess.location,
        country=guess.country,
    )
    job, fit, in_list = pipe.ingest_manual(raw)
    assert not in_list and job.sources[0].startswith("manual:") and fit.score == 40
    d = diagnose(cfg, job, fit, pipe.why_not(job), in_list, probe=False)
    codes = [r.code for r in d.reasons]
    assert codes[:2] == ["site", "recruiter"] and "LinkedIn" in d.reasons[0].text
    assert "below_bar" in codes and not d.apply_now
    stored = JobRepo(session).get(job.fingerprint)
    assert stored and stored.company == "Recruiter (client not named)"


def test_manual_job_level_reason_and_duplicate(session: Session) -> None:
    from jobradar_orchestrator.manual import diagnose, manual_raw

    CrawlPipeline(_cfg(), session).run()  # stores Staff Engineer @ Acme SG
    cfg = _cfg()
    cfg.search.levels = [Level.LEAD]
    pipe = CrawlPipeline(cfg, session)
    raw = manual_raw(
        title="Staff Engineer",
        company="Acme",
        description="python " * 20,
        url="https://acme.example/jobs/1",
        country=Country.SG,
    )
    job, fit, in_list = pipe.ingest_manual(raw)
    assert in_list  # same company + title + country as the crawled job
    d = diagnose(cfg, job, fit, pipe.why_not(job), in_list, probe=False)
    codes = [r.code for r in d.reasons]
    assert codes[0] == "in_list" and "level" in codes and "not_watched" in codes


def test_manual_and_alert_jobs_survive_crawls_then_expire(session: Session) -> None:
    from datetime import timedelta

    from jobradar_core.models import utcnow
    from jobradar_orchestrator.manual import manual_raw
    from jobradar_storage.db import JobRow

    pipe = CrawlPipeline(_cfg(), session)
    job, _, _ = pipe.ingest_manual(
        manual_raw(title="Lead Engineer", company="Beta", description="x" * 60, country=Country.MY)
    )
    CrawlPipeline(_cfg(), session).run()
    assert JobRepo(session).get(job.fingerprint).active  # type: ignore[union-attr]
    row = session.get(JobRow, job.fingerprint)
    assert row is not None
    row.last_seen = utcnow() - timedelta(days=31)
    session.commit()
    CrawlPipeline(_cfg(), session).run()
    assert not JobRepo(session).get(job.fingerprint).active  # type: ignore[union-attr]


def test_find_board_tries_each_ats(monkeypatch: pytest.MonkeyPatch) -> None:
    from jobradar_orchestrator import manual

    class Board:
        countries = ("my",)

        def __init__(self, ats: str) -> None:
            self.ats = ats

        def fetch_board(self, board: str) -> list[int]:
            if self.ats != "lever":
                raise RuntimeError("404")
            return [1, 2, 3]

    monkeypatch.setattr(manual.registry, "create", lambda kind, ats, **kw: Board(ats))
    hit = manual.find_board("Acme Pay Pte. Ltd.")
    assert hit and (hit.ats, hit.board, hit.jobs) == ("lever", "acmepay", 3)


# ---- your salary data points train the estimator ----


class PayNormalizer(FakeNormalizer):
    def normalize(self, r: RawJob) -> Job:
        job = super().normalize(r)
        if r.salary_min or r.salary_max:
            sal = SalaryRange(
                currency=r.salary_currency or "MYR", min=r.salary_min, max=r.salary_max
            )
            job = job.model_copy(update={"salary": sal})
        return job


class ThresholdSalary:
    """Estimates only for markets with at least `min_country` labelled rows (like the GBM)."""

    name, version, min_country = "threshold", "1", 3

    def __init__(self, **_: object) -> None:
        self.per: dict[str, int] = {}

    def fit(self, labelled: list[Job]) -> None:
        self.per = {}
        for j in labelled:
            self.per[j.country.value] = self.per.get(j.country.value, 0) + 1

    def estimate(self, job: Job, currency: str) -> SalaryRange | None:
        if self.per.get(job.country.value, 0) < self.min_country:
            return None
        return SalaryRange(currency=currency, min=1, max=2, source=SalarySource.ESTIMATED)


def test_salary_data_points_turn_on_estimates(session: Session) -> None:
    from jobradar_core.models import SalaryPoint
    from jobradar_storage import DocumentRepo

    registry.register("normalizer", "pay", PayNormalizer)
    registry.register("salary_estimator", "threshold", ThresholdSalary)
    cfg = _cfg()
    cfg.modules.normalizer = ModuleChoice(impl="pay")
    cfg.modules.salary_estimator = ModuleChoice(impl="threshold")
    pipe = CrawlPipeline(cfg, session)
    pipe.run()
    my = next(j for j in pipe.active_jobs() if j.country is Country.MY)
    assert my.salary_estimate is None  # no Malaysian salary data yet
    data = pipe.salary_data()["countries"]["MY"]
    assert data == {
        "rows": 0,
        "from_you": 0,
        "needed": 3,
        "estimates_on": False,
        "low_confidence_below": 60,
        "derived": None,
    }

    points = [
        SalaryPoint(
            id=f"p{i}",
            title="Lead Engineer",
            country=Country.MY,
            min=15000 + i,
            max=20000,
            currency="MYR",
        )
        for i in range(3)
    ] + [
        SalaryPoint(id="x", title="Product Designer", country=Country.MY, min=9000, currency="MYR")
    ]
    DocumentRepo(session).save(
        pipe.SALARY_POINTS, {"points": [p.model_dump(mode="json") for p in points]}
    )
    rows = pipe.salary_point_jobs()
    assert len(rows) == 3  # the designer has no title family here: not a usable row
    assert all(r.salary and r.salary.min and r.salary.min >= 15000 for r in rows)
    assert pipe.salary_data()["countries"]["MY"]["estimates_on"] is True
    assert pipe.salary_data()["countries"]["MY"]["from_you"] == 3

    assert pipe.reestimate() >= 1
    my = next(j for j in pipe.active_jobs() if j.country is Country.MY)
    assert my.salary_estimate and my.salary_estimate.source == "estimated"
    sg = next(j for j in pipe.active_jobs() if j.country is Country.SG)
    assert sg.salary_estimate is None  # SG still has no data


class DerivingSalary(ThresholdSalary):
    """Like the GBM with `derive: {MY: {from: SG, ratio: 0.5}}`."""

    name = "deriving"
    derive: ClassVar[dict[str, dict[str, object]]] = {"MY": {"from": "SG", "ratio": 0.5}}

    def derivation(self, country: str) -> dict[str, object] | None:
        return {"from": "SG", "ratio": 0.5, "fitted_on": 0} if country == "MY" else None


def test_salary_data_reports_derived_estimates(session: Session) -> None:
    registry.register("salary_estimator", "deriving", DerivingSalary)
    cfg = _cfg()
    cfg.modules.salary_estimator = ModuleChoice(impl="deriving")
    data = CrawlPipeline(cfg, session).salary_data()["countries"]
    assert data["MY"]["estimates_on"] is True
    assert data["MY"]["derived"] == {"from": "SG", "ratio": 0.5, "fitted_on": 0}
    assert data["SG"]["derived"] is None and data["SG"]["estimates_on"] is False


# ---- "Add to JobRadar" button ----

_LINKEDIN_PAGE = """Home\nMy Network\nJobs\nMessaging\nHead of Engineering\nInsureCo · Kuala Lumpur
About the job
We are hiring a Head of Engineering to lead and grow a team of 25 engineers across three squads.
You will own the technical roadmap, hire senior engineers and managers, and partner with product
on delivery. 10+ years of experience, 4+ managing managers. Kuala Lumpur, hybrid.
Set alert for similar jobs
People also viewed\nStaff Engineer\n"""


def test_parse_page_linkedin_titles() -> None:
    from jobradar_orchestrator.manual import parse_page

    p, body = parse_page(
        "(3) InsureCo hiring Head of Engineering in Kuala Lumpur, Federal Territory of Kuala "
        "Lumpur, Malaysia | LinkedIn",
        "https://www.linkedin.com/jobs/view/123",
        _LINKEDIN_PAGE,
    )
    assert (p.title, p.company, p.location, p.country) == (
        "Head of Engineering",
        "InsureCo",
        "Kuala Lumpur, Malaysia",
        "MY",
    )
    assert body.startswith("About the job") and "People also viewed" not in body
    assert "Messaging" not in body
    p2, _ = parse_page("Head of Engineering | InsureCo | LinkedIn", "", _LINKEDIN_PAGE)
    assert (p2.title, p2.company) == ("Head of Engineering", "InsureCo")


def test_parse_page_jobstreet_and_careers_titles() -> None:
    from jobradar_orchestrator.manual import parse_page

    p, _ = parse_page(
        "Senior Software Engineer Job in Petaling Jaya, Selangor - Jobstreet", "", _LINKEDIN_PAGE
    )
    assert (p.title, p.location, p.country) == (
        "Senior Software Engineer",
        "Petaling Jaya, Malaysia",
        "MY",
    )
    p2, _ = parse_page("Staff Engineer at Acme Pte Ltd - Careers", "", _LINKEDIN_PAGE)
    assert (p2.title, p2.company) == ("Staff Engineer", "Acme Pte Ltd")
    p3, _ = parse_page("Life at Acme | Blog", "", _LINKEDIN_PAGE)  # not a job title
    assert p3.title == "Head of Engineering"  # from the page text instead


def test_clean_page_text_keeps_short_pages_whole() -> None:
    from jobradar_orchestrator.manual import clean_page_text

    assert clean_page_text("About the job\nshort") == "About the job\nshort"


@respx.mock(assert_all_called=False)
def test_starter_list_answers_find_board_without_network() -> None:
    from jobradar_orchestrator.employers import known_boards, starter_list
    from jobradar_orchestrator.manual import find_board

    hit = find_board("Intel")  # respx would fail any real request
    assert hit is not None and hit.ats == "workday" and hit.board == "intel/wd1/External"
    assert (
        known_boards()["successfactors"]["careers.alliancebank.com.my"] == "Alliance Bank Malaysia"
    )
    st = starter_list()
    assert {e.group for e in st.employers} <= set(st.groups)


def _jobs(session: Session, *descs: str) -> list[Job]:
    jobs = [
        Job(
            title=f"Staff Engineer {i}",
            company=f"Co{i}",
            url=f"u{i}",
            country=Country.SG,
            level=Level.STAFF,
            description=d,
        )
        for i, d in enumerate(descs)
    ]
    for j in jobs:
        JobRepo(session).upsert(j)
    session.commit()
    return jobs


def test_dealbreakers_ignore_lower_or_hide(session: Session) -> None:
    onsite = "Build APIs in Python.\nThis role is fully onsite in our office."
    (job,) = _jobs(session, onsite)
    cfg = _cfg()
    ((_, fs),) = CrawlPipeline(cfg, session).score_jobs([job], with_chance=False)
    assert [d["key"] for d in fs.dealbreakers] == ["onsite_only"] and fs.hidden is None
    base = fs.score
    cfg.tuning.dealbreakers = {"onsite_only": "lower"}
    ((_, fs),) = CrawlPipeline(cfg, session).score_jobs([job], with_chance=False)
    assert fs.score == base - 10 and fs.reasons[0] == "On-site only (-10)"
    cfg.tuning.dealbreakers = {"onsite_only": "hide"}
    ((_, fs),) = CrawlPipeline(cfg, session).score_jobs([job], with_chance=False)
    assert fs.hidden == "On-site only (hidden in Tuning)"


def test_not_for_me_hides_undo_and_suggests(session: Session) -> None:
    from jobradar_orchestrator.feedback import (
        active_feedback,
        apply_change,
        clear_feedback,
        save_feedback,
        tuning_suggestions,
    )

    jobs = _jobs(session, "a", "b", "c", "d")
    cfg = _cfg()
    p = CrawlPipeline(cfg, session)
    save_feedback(session, jobs[0].fingerprint, "onsite_only")
    ((_, fs),) = p.score_jobs([jobs[0]], with_chance=False)
    assert fs.hidden == "Not for me: on-site only"
    clear_feedback(session, jobs[0].fingerprint)
    ((_, fs),) = p.score_jobs([jobs[0]], with_chance=False)
    assert fs.hidden is None and active_feedback(session) == {}
    with pytest.raises(ValueError):
        save_feedback(session, jobs[0].fingerprint, "nope")
    for j in jobs[:3]:
        save_feedback(session, j.fingerprint, "onsite_only")
    save_feedback(session, jobs[3].fingerprint, "company")
    fb = active_feedback(session)
    by_fp = {j.fingerprint: j for j in jobs}
    sug = {s.id: s for s in tuning_suggestions(fb, by_fp, {}, cfg)}
    assert sug["dealbreaker:onsite_only"].count == 3
    assert sug["exclude_companies:company"].change.values == ["Co3"]
    prefs = apply_change(
        {"search": {"exclude_companies": ["X"]}}, sug["exclude_companies:company"].change
    )
    prefs = apply_change(prefs, sug["dealbreaker:onsite_only"].change)
    assert prefs["search"]["exclude_companies"] == ["X", "Co3"]
    assert prefs["tuning"]["dealbreakers"] == {"onsite_only": "hide"}
    cfg.tuning.dealbreakers = {"onsite_only": "hide"}
    assert "dealbreaker:onsite_only" not in {s.id for s in tuning_suggestions(fb, by_fp, {}, cfg)}


def test_personal_model_needs_30_labels_then_nudges() -> None:
    from jobradar_core.models import WorkMode
    from jobradar_orchestrator.feedback import train

    def ex(i: int, mode: WorkMode, y: int) -> tuple[Job, FitScore, int]:
        j = Job(title=f"T{i}", company="c", url="u", work_mode=mode)
        return j, FitScore(score=60, impl="x"), y

    liked = [ex(i, WorkMode.REMOTE, 1) for i in range(15)]
    disliked = [ex(i, WorkMode.ONSITE, 0) for i in range(15, 30)]
    assert train(liked[:10] + disliked[:10]) is None  # 20 labels: not yet
    assert train(liked + [ex(99, WorkMode.ONSITE, 0)] * 4) is None  # too few of one kind
    m = train(liked + disliked)
    assert m is not None and m.labels == 30
    remote, _, _ = ex(100, WorkMode.REMOTE, 1)
    onsite, _, _ = ex(101, WorkMode.ONSITE, 0)
    up = m.adjust(remote, FitScore(score=60, impl="x"))
    down = m.adjust(onsite, FitScore(score=60, impl="x"))
    assert 60 < up.score <= 70 and 50 <= down.score < 60
    assert up.reasons[0].startswith("Learned from your 30 choices")
    assert "learned" in up.components


def test_failed_crawl_is_marked_finished(session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    from jobradar_storage import CrawlRunRepo

    p = CrawlPipeline(_cfg(), session)

    def boom(res: object) -> object:
        raise RuntimeError("network down")

    monkeypatch.setattr(p, "fetch", boom)
    with pytest.raises(RuntimeError):
        p.run()
    run = CrawlRunRepo(session).latest(1)[0]
    assert run.finished_at is not None and "network down" in run.errors["crawl"]


def test_crawl_cut_off_by_a_restart_is_closed(session: Session) -> None:
    from datetime import timedelta

    from jobradar_core.models import utcnow
    from jobradar_storage import CrawlRunRepo
    from jobradar_storage.db import CrawlRunRow

    old = utcnow() - timedelta(minutes=40)
    session.add(CrawlRunRow(id="dead", started_at=old, errors={}))
    session.add(
        CrawlRunRow(id="alive", started_at=old, errors={}, progress={"at": utcnow().isoformat()})
    )
    session.commit()
    assert CrawlRunRepo(session).close_dead() == 1
    dead, alive = session.get(CrawlRunRow, "dead"), session.get(CrawlRunRow, "alive")
    assert dead is not None and dead.finished_at and "restarted" in dead.errors["crawl"]
    assert alive is not None and alive.finished_at is None


def test_slow_source_is_stopped_and_progress_saved(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    from jobradar_orchestrator import pipeline as pl
    from jobradar_storage import CrawlRunRepo

    p = CrawlPipeline(_cfg(), session)
    p.source_time_limit = 0.0  # type: ignore[attr-defined]
    clock = iter(range(0, 10_000, 5))
    monkeypatch.setattr(pl.time, "monotonic", lambda: float(next(clock)))
    res = p.run()
    assert res.errors and all("slow" in v for v in res.errors.values())
    run = CrawlRunRepo(session).latest(1)[0]
    assert run.finished_at is not None and (run.progress or {}).get("step") == "done"
