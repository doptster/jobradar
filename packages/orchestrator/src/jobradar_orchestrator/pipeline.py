"""Crawl pipeline: expand titles -> sources -> normalize -> filter -> enrich -> dedupe -> store.

The orchestrator never imports a feature module. It asks the registry for whatever
implementation config.yaml names, so each stage can be replaced independently.
"""

from __future__ import annotations

import logging
import re
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from jobradar_core import registry
from jobradar_core.config import AppConfig, ModuleChoice
from jobradar_core.contracts import (
    Deduper,
    FitScorer,
    JobSource,
    Normalizer,
    ResponsePredictor,
    SalaryEstimator,
    SkillExtractor,
    TitleExpander,
)
from jobradar_core.events import CrawlCompleted, EventBus, JobDiscovered, JobUpdated
from jobradar_core.events import bus as default_bus
from jobradar_core.fx import COUNTRY_CURRENCY, DEFAULT_FX, convert
from jobradar_core.models import (
    Country,
    FitScore,
    Job,
    Level,
    Profile,
    RawJob,
    SalaryPeriod,
    SalaryPoint,
    SalaryRange,
    SearchQuery,
    company_key,
    utcnow,
)
from jobradar_storage import (
    ApplicationRepo,
    DocumentRepo,
    FitScoreRepo,
    JobFilter,
    JobRepo,
    email_password,
)
from jobradar_storage.db import CrawlRunRow
from sqlalchemy.orm import Session

from .feedback import Feedback, PersonalModel, active_feedback, hidden_reason, train

log = logging.getLogger(__name__)

SOURCE_TIME_LIMIT = 600.0  # s: one slow or blocking site must not hold up the whole crawl
HEARTBEAT = 20.0  # s between progress saves while a source is being read


class _TooSlow(Exception):
    pass


# Remote roles outside the user's countries only count when open to the wider region.
_OPEN_REGION = re.compile(r"apac|asia|anywhere|global|worldwide|south ?east asia|sea\b", re.I)


@dataclass
class CrawlResult:
    run_id: str
    fetched: int = 0
    kept: int = 0
    discovered: int = 0
    updated: int = 0
    deactivated: int = 0
    scored: int = 0
    errors: dict[str, str] = field(default_factory=dict)


def _make(kind: str, choice: ModuleChoice) -> Any:
    opts = {k: v for k, v in choice.model_dump().items() if k != "impl"}
    return registry.create(kind, choice.impl, **opts)


class _RoleBlender:
    """Blends the rule fit with career-match's resume-vs-JD role match (when a resume exists)."""

    def __init__(self, resume_text: str, descriptions: list[str]) -> None:
        self.resume = resume_text
        self.enabled = bool(resume_text.strip())
        if self.enabled:
            from jobradar_career_match import fit_idf, role_settings, wording_ceiling

            self.idf = fit_idf([*descriptions, resume_text])
            self.ceiling = wording_ceiling(resume_text, descriptions, self.idf)
            self.share = role_settings()["share"]

    def blend(self, fs: FitScore, job: Job) -> FitScore:
        if not self.enabled or not job.description.strip():
            return fs
        from jobradar_career_match import compare

        m = compare(self.resume, job.description, self.idf, self.ceiling)
        score = round((1 - self.share) * fs.score + self.share * m.score * 100, 1)
        return fs.model_copy(
            update={
                "score": score,
                "components": {**fs.components, **{k: v for k, v in m.parts.items()}},
                "reasons": [*m.reasons[:2], *fs.reasons],
                "gaps": [*fs.gaps, *m.gaps],
                "role": m.model_dump(),
            }
        )


class _Tuning:
    """Your Tuning choices: hide or down-rank jobs by specialty, hide by title keyword, boost
    by keyword. Runs after the role blend; fit-score itself stays untouched."""

    def __init__(self, cfg: AppConfig, resume_text: str) -> None:
        from jobradar_career_match.specialty import resume_specialties, specialty_labels, yours

        self.labels = specialty_labels()
        self.mine = yours(resume_specialties(resume_text)) if resume_text.strip() else []
        self.t = cfg.tuning
        self.choice = specialty_choices(cfg, self.mine)
        self.hide_kw = [k.strip().lower() for k in cfg.search.exclude_keywords if k.strip()]
        self.visa_for = {c.value for c in self.t.needs_visa_for}
        self.boost = [
            (k.strip(), re.compile(rf"\b{re.escape(k.strip())}\b", re.I))
            for k in self.t.boost_keywords
            if k.strip()
        ]

    def apply(self, fs: FitScore, job: Job) -> FitScore:
        from jobradar_career_match.specialty import job_specialty
        from jobradar_career_match.work_auth import work_auth

        sp = job_specialty(job.title, job.description).primary
        wa = work_auth(job.description, job.country.value)
        choice = self.choice.get(sp) if sp else None
        label = self.labels.get(sp or "", "")
        score, reasons, comp = fs.score, list(fs.reasons), dict(fs.components)
        low = job.title.lower()
        kw = next((k for k in self.hide_kw if k in low), None)
        hidden = f'Title has "{kw}" (hidden in Tuning)' if kw else None
        if choice == "hide":
            hidden = hidden or f"{label} (hidden in Tuning)"
        visa = (
            self.t.work_auth.get(wa.flag, "ignore")
            if wa and job.country.value in self.visa_for
            else "ignore"
        )
        if wa and visa == "hide":
            hidden = hidden or f"{job.country.value}: {wa.label} (hidden in Tuning)"
        elif wa and visa == "ok" and self.t.ok_penalty:
            score -= self.t.ok_penalty
            reasons.insert(0, f"{job.country.value}: {wa.label} (-{self.t.ok_penalty:g})")
        if choice == "ok":
            comp["specialty"] = 0.5
            if self.t.ok_penalty:
                score -= self.t.ok_penalty
                reasons.insert(0, f"Outside your specialties: {label} (-{self.t.ok_penalty:g})")
        elif choice == "want":
            comp["specialty"] = 1.0
            reasons.insert(0, f"Your specialty: {label}")
        from jobradar_career_match import dealbreakers

        found = dealbreakers(job.title, job.description)
        for d in found:
            act = self.t.dealbreakers.get(d.key, "ignore")
            if act == "hide":
                hidden = hidden or f"{d.label} (hidden in Tuning)"
            elif act == "lower" and self.t.dealbreaker_penalty:
                score -= self.t.dealbreaker_penalty
                reasons.insert(0, f"{d.label} (-{self.t.dealbreaker_penalty:g})")
        text = f"{job.title}\n{job.description}"
        boosts = [k for k, rx in self.boost if rx.search(text)]
        if boosts and self.t.boost_points:
            score += self.t.boost_points
            reasons.insert(0, f"Boosted: {', '.join(boosts)} (+{self.t.boost_points:g})")
        return fs.model_copy(
            update={
                "score": round(min(100.0, max(0.0, score)), 1),
                "components": comp,
                "reasons": reasons,
                "specialty": sp,
                "hidden": hidden,
                "work_auth": wa.model_dump() if wa else None,
                "dealbreakers": [d.model_dump() for d in found],
            }
        )


def _title_overlap(a: str, b: str) -> float:
    ta, tb = (set(re.findall(r"[a-z0-9]+", x.lower())) for x in (a, b))
    return len(ta & tb) / len(ta | tb) if ta and tb else 0.0


def specialty_choices(cfg: AppConfig, mine: list[str]) -> dict[str, str]:
    """want / ok / hide per specialty: your saved choice, else "want" for your resume's
    specialties and their adjacent ones (all of them if the resume shows none), else "ok"."""
    from jobradar_career_match.specialty import default_wanted, specialty_labels

    saved, wanted = cfg.tuning.specialties, default_wanted(mine)
    return {k: saved.get(k) or ("want" if k in wanted else "ok") for k in specialty_labels()}


def build_profile(
    cfg: AppConfig, resume: dict[str, Any] | None = None, skills: SkillExtractor | None = None
) -> Profile:
    """Profile from config, enriched with skills found in the uploaded resume."""
    p = cfg.profile
    found: list[str] = []
    if resume and skills:
        found = skills.extract(" ".join([resume.get("text", ""), *resume.get("skills", [])]))
    years = p.years_experience
    if years is None and resume:
        from jobradar_career_match import years_of_experience

        years = years_of_experience(resume.get("text", ""))
    return Profile(
        name=p.name or (resume or {}).get("name") or None,
        current_title=p.current_title,
        current_level=p.current_level,
        years_experience=years,
        skills=list(dict.fromkeys([*p.skills, *found])),
        summary=(resume or {}).get("summary", ""),
        resume_text=(resume or {}).get("text", ""),
    )


def build_queries(cfg: AppConfig, titles: list[str]) -> list[SearchQuery]:
    qs: list[SearchQuery] = []
    for r in cfg.search.regions:
        cities: list[str | None] = [*r.cities] or [None]
        for t in titles:
            for city in cities:
                qs.append(
                    SearchQuery(
                        title=t,
                        country=r.country,
                        city=city,
                        remote=r.remote,
                        posted_within_days=cfg.search.posted_within_days,
                    )
                )
    return qs


class CrawlPipeline:
    def __init__(self, cfg: AppConfig, session: Session, bus: EventBus = default_bus) -> None:
        self.cfg, self.s, self.bus = cfg, session, bus
        m = cfg.modules
        self.expander: TitleExpander = _make("title_expander", m.title_expander)
        norm = m.normalizer.model_copy()
        if not hasattr(norm, "currency"):  # normalise salaries to the user's currency
            norm = ModuleChoice.model_validate(
                {**m.normalizer.model_dump(), "currency": cfg.search.salary.currency}
            )
        self.normalizer: Normalizer = _make("normalizer", norm)
        self.deduper: Deduper = _make("deduper", m.deduper)
        self.skills: SkillExtractor = _make("skill_extractor", m.skill_extractor)
        self._families: set[str | None] = set()
        self.scorer: FitScorer = _make("fit_scorer", m.fit_scorer)
        self.salary: SalaryEstimator | None = (
            None
            if m.salary_estimator.impl == "none"
            else _make("salary_estimator", m.salary_estimator)
        )

    # ---- stages -------------------------------------------------------------
    def titles(self) -> list[str]:
        s = self.cfg.search
        if not s.expand_titles:
            return list(s.titles)
        skip = {t.lower() for t in s.skip_titles}
        return [t for t in self.expander.expand(s.titles, s.levels) if t.lower() not in skip]

    def sources(self) -> dict[str, JobSource]:
        out: dict[str, JobSource] = {}
        for key, sc in self.cfg.enabled_sources().items():
            opts = {k: v for k, v in sc.model_dump().items() if k not in {"enabled", "impl"}}
            if key == "email_alerts":  # mailbox settings live in the `email` section
                e = self.cfg.email
                opts = {
                    "host": e.host,
                    "username": e.username,
                    "password_env": e.password_env,
                    "password": email_password(self.cfg, self.s),
                    "folder": e.folder,
                    **{k: v for k, v in opts.items() if v},
                }
            if "boards" in opts:  # starter-list companies get their proper names
                from .employers import known_boards

                opts["names"] = {
                    **known_boards().get(sc.impl or key, {}),
                    **(opts.get("names") or {}),
                }
            out[key] = registry.create("sources", sc.impl or key, **opts)
        return out

    def _progress(self, **kw: Any) -> None:
        """Save what a running crawl is doing (and that it's alive) on its run row."""
        row = getattr(self, "_run_row", None)
        if row is None:
            return
        row.progress = {**(row.progress or {}), **kw, "at": utcnow().isoformat()}
        self.s.commit()

    def fetch(self, res: CrawlResult) -> tuple[list[RawJob], set[str]]:
        titles = self.titles()
        queries = build_queries(self.cfg, titles)
        raws: dict[tuple[str, str], RawJob] = {}
        ok_sources: set[str] = set()
        srcs = self.sources()
        limit = getattr(self, "source_time_limit", SOURCE_TIME_LIMIT)
        self._progress(step="fetching", total=len(srcs), done=0, found=0)
        for i, (key, src) in enumerate(srcs.items()):
            t0 = last = time.monotonic()
            n = 0
            self._progress(source=key, done=i, found=len(raws))

            def tick(t0: float = t0) -> None:
                nonlocal last
                now = time.monotonic()
                if now - last > HEARTBEAT:
                    self._progress(found=len(raws))
                    last = now
                if now - t0 > limit:
                    raise _TooSlow

            try:
                qs = queries if src.supports_query else queries[:1]
                for q in qs:
                    for r in src.search(q):
                        raws[(r.source, r.external_id)] = r
                        n += 1
                        tick()
                    tick()
                ok_sources.add(src.name)
            except _TooSlow:
                log.warning("source %s: stopped after %.0fs", key, time.monotonic() - t0)
                res.errors[key] = (
                    f"stopped after {limit / 60:.0f} min (the site is slow); "
                    f"kept the {n} jobs found so far"
                )
            except Exception as e:  # one broken source must not kill the run
                log.exception("source %s failed", key)
                res.errors[key] = f"{type(e).__name__}: {e}"
            log.info("source %s: %d jobs in %.0fs", key, n, time.monotonic() - t0)
        res.fetched = len(raws)
        self._progress(step="processing", source=None, done=len(srcs), found=len(raws))
        return list(raws.values()), ok_sources

    def families(self) -> set[str | None]:
        """Title families of the (expanded) search titles; they decide which jobs are relevant."""
        if not self._families:
            self._families = {self.expander.classify(t).family for t in self.titles()} - {None}
        return self._families

    def why_not(self, job: Job) -> list[tuple[str, str]]:
        """Why the crawl would drop this job, as (code, detail) pairs; empty = it's kept.
        This is the one filter `wanted()` uses, so explanations can't drift from it."""
        s = self.cfg.search
        out: list[tuple[str, str]] = []
        countries = {r.country for r in s.regions}
        remote_ok = any(r.remote for r in s.regions)
        if job.country not in countries and not (
            remote_ok and job.work_mode == "remote" and _OPEN_REGION.search(job.location or "")
        ):
            out.append(("country", job.country.value))
        low_title = job.title.lower()
        kw = next((k for k in s.exclude_keywords if k.lower() in low_title), None)
        if kw:
            out.append(("keyword", kw))
        if job.company.lower() in {c.lower() for c in s.exclude_companies}:
            out.append(("company", job.company))
        if s.levels and job.level not in s.levels and job.level is not Level.UNKNOWN:
            out.append(("level", job.level.value))
        fams = self.families()
        if fams and job.title_family not in fams:
            out.append(("family", job.title_family or "not a software role"))
        return out

    def wanted(self, job: Job) -> bool:
        return not self.why_not(job)

    def enrich(self, job: Job) -> Job:
        info = self.expander.classify(job.title, job.description)
        skills = self.skills.extract(f"{job.title}\n{job.description}")
        job = job.model_copy(
            update={
                "level": info.level,
                "track": info.track,
                "title_family": info.family,
                "skills": skills,
            }
        )
        return job

    def estimate_salaries(self, jobs: list[Job], labelled_extra: list[Job]) -> list[Job]:
        """Train on every listed salary we know (this crawl + history), fill the gaps."""
        if not self.salary:
            return jobs
        seen = {j.fingerprint for j in labelled_extra}
        train = labelled_extra + [j for j in jobs if j.salary and j.fingerprint not in seen]
        self.salary.fit(train)
        cur = self.cfg.search.salary.currency
        out = []
        for j in jobs:
            if not j.salary:
                est = self.salary.estimate(j, cur)
                j = j.model_copy(update={"salary_estimate": self.localise(est, j)})
            out.append(j)
        return out

    def localise(self, rng: SalaryRange | None, job: Job) -> SalaryRange | None:
        """Add the job-currency view (e.g. SGD for SG roles) to a range in user currency."""
        if rng is None or rng.local_currency:
            return rng
        local = COUNTRY_CURRENCY.get(job.country, rng.currency)
        rates = {**DEFAULT_FX, **getattr(self.normalizer, "fx", {})}
        try:
            return rng.model_copy(
                update={
                    "local_currency": local,
                    "local_min": convert(rng.min, rng.currency, local, rates),
                    "local_max": convert(rng.max, rng.currency, local, rates),
                }
            )
        except KeyError:
            return rng

    def ingest_manual(self, raw: RawJob) -> tuple[Job, FitScore, bool]:
        """Add one job you found yourself (a recruiter DM, a link): the same steps as a crawl
        for a single job, then score and save it. Returns (job, fit, already_in_list)."""
        job = self.enrich(self.normalizer.normalize(raw))
        repo = JobRepo(self.s)
        if self.salary and not job.salary:
            try:
                job = self.estimate_salaries([job], self.training_rows())[0]
            except Exception:
                log.exception("salary estimate for a manual job failed")
        # the same job may already be in the list under a slightly different title or city
        key = company_key(job.company)
        twin = repo.get(job.fingerprint) or next(
            (
                j
                for j in repo.search(JobFilter(limit=5000))[0]
                if company_key(j.company) == key
                and j.country == job.country
                and _title_overlap(j.title, job.title) >= 0.85
            ),
            None,
        )
        now = utcnow()
        if twin is not None:  # the configured deduper merges it into the stored job
            job = self.deduper.dedupe([twin, job], {})[0]
        job = job.model_copy(
            update={
                "first_seen": twin.first_seen if twin else now,
                "last_seen": now,
                "active": True,
            }
        )
        repo.upsert(job)
        fs = self.score_jobs([job])[0][1]
        FitScoreRepo(self.s).upsert(job.fingerprint, fs)
        self.s.commit()
        return job, fs, twin is not None

    def update_manual_salary(
        self, fp: str, lo: float | None, hi: float | None, currency: str | None
    ) -> tuple[Job, FitScore]:
        """Set, change or clear (all None) the monthly salary of a job you added yourself,
        then re-score it. The range goes through the normalizer like a listed salary."""
        repo = JobRepo(self.s)
        job = repo.get(fp)
        if job is None:
            raise KeyError(fp)
        if not any(src.startswith("manual:") for src in job.sources):
            raise ValueError("only jobs you added yourself can be edited")
        salary = None
        if lo is not None or hi is not None:
            raw = RawJob(
                source="manual",
                external_id="salary",
                url=job.url,
                title=job.title,
                company=job.company,
                location=job.location,
                country_hint=job.country,
                salary_min=lo,
                salary_max=hi,
                salary_currency=currency,
                salary_period=SalaryPeriod.MONTHLY,
            )
            salary = self.normalizer.normalize(raw).salary
        job = job.model_copy(update={"salary": salary, "last_seen": utcnow()})
        repo.upsert(job)
        fs = self.score_jobs([job])[0][1]
        FitScoreRepo(self.s).upsert(job.fingerprint, fs)
        self.s.commit()
        return job, fs

    #: Document kind holding your salary data points ({"points": [SalaryPoint, ...]}).
    SALARY_POINTS = "salary_points"

    def salary_points(self) -> list[SalaryPoint]:
        doc = DocumentRepo(self.s).latest(self.SALARY_POINTS) or {}
        return [SalaryPoint.model_validate(p) for p in doc.get("points", [])]

    def salary_point_jobs(self) -> list[Job]:
        """Your data points as labelled rows, through the same normalizer and enrichment as
        a crawled job (currency, period, level, title family)."""
        out = []
        for p in self.salary_points():
            raw = RawJob(
                source="salary_point",
                external_id=p.id,
                url="",
                title=p.title,
                company="(your data point)",
                country_hint=p.country,
                salary_min=p.min,
                salary_max=p.max,
                salary_currency=p.currency,
                salary_period=p.period,
            )
            try:
                job = self.enrich(self.normalizer.normalize(raw))
            except Exception:
                log.exception("salary data point %s couldn't be read", p.id)
                continue
            if job.salary and job.title_family:
                out.append(job)
        return out

    def training_rows(self) -> list[Job]:
        """Every listed salary we know: crawled and alert-email jobs, salaries you entered on
        jobs you added, and your data points."""
        return JobRepo(self.s).listed_salaries() + self.salary_point_jobs()

    def salary_data(self) -> dict[str, Any]:
        """How much salary data each market has, and whether estimates are on there."""
        rows = self.training_rows()
        points = {j.fingerprint for j in self.salary_point_jobs()}
        need = int(getattr(self.salary, "min_country", 20)) if self.salary else 0
        medium = 60  # the estimator's medium-confidence bar (see jobradar_salary_estimator.gbm)
        counts = {c: sum(j.country == c for j in rows) for c in (Country.MY, Country.SG)}
        # estimators that can derive a short market from another (the GBM, opt-in)
        derives = getattr(self.salary, "derive", None)
        derivation = getattr(self.salary, "derivation", None)
        if (
            self.salary
            and derives
            and any(n < need and c.value in derives for c, n in counts.items())
        ):
            self.salary.fit(rows)  # the fitted ratio says whether derived estimates are on
        out: dict[str, Any] = {}
        for c in (Country.MY, Country.SG):
            mine = [j for j in rows if j.country == c]
            n = len(mine)
            derived = derivation(c.value) if derives and derivation and n < need else None
            out[c.value] = {
                "rows": n,
                "from_you": sum(j.fingerprint in points for j in mine)
                + sum(any(s.startswith("manual:") for s in j.sources) for j in mine),
                "needed": need,
                "estimates_on": bool(self.salary) and (n >= need or derived is not None),
                "low_confidence_below": medium,
                # {"from": "SG", "ratio": 0.48, "fitted_on": 4}: estimates are the other
                # market's pay times the ratio until this one has `needed` salaries
                "derived": derived,
            }
        return {"enabled": bool(self.salary), "countries": out}

    def reestimate(self) -> int:
        """Retrain and re-estimate every active job without a listed salary (e.g. after you
        add a data point). Returns how many now have an estimate."""
        if not self.salary:
            return 0
        jobs = [j for j in self.active_jobs() if not j.salary]
        repo = JobRepo(self.s)
        n = 0
        for j in self.estimate_salaries(jobs, self.training_rows()):
            repo.upsert(j)
            n += j.salary_estimate is not None
        self.s.flush()
        return n

    def active_jobs(self) -> list[Job]:
        repo, jobs, offset = JobRepo(self.s), [], 0
        while batch := repo.search(JobFilter(limit=500, offset=offset))[0]:
            jobs += batch
            offset += len(batch)
        return jobs

    def score_jobs(
        self, jobs: list[Job], profile: Profile | None = None, with_chance: bool = True
    ) -> list[tuple[Job, FitScore]]:
        """Score jobs without saving: rule fit, blended with the resume-vs-JD role match,
        then your Tuning (specialties, keywords)."""
        profile = profile or build_profile(
            self.cfg, DocumentRepo(self.s).latest("resume"), self.skills
        )
        predictor = self.response_predictor() if with_chance else None
        role = _RoleBlender(profile.resume_text, [j.description for j in jobs])
        tuning = _Tuning(self.cfg, profile.resume_text)
        fb = active_feedback(self.s)
        learned = self.personal_model(fb) if self.cfg.tuning.learn else None
        out = []
        for job in jobs:
            fs = role.blend(self.scorer.score(profile, self.cfg.search, job), job)
            fs = tuning.apply(fs, job)
            if learned is not None:
                fs = learned.adjust(job, fs)
            if job.fingerprint in fb:
                fs = fs.model_copy(update={"hidden": hidden_reason(fb[job.fingerprint])})
            if predictor is not None:
                fs = fs.model_copy(update={"chance": predictor.predict(job, fs)})
            out.append((job, fs))
        return out

    def score_all(self, profile: Profile | None = None) -> int:
        """(Re)score and save every active job."""
        fits = FitScoreRepo(self.s)
        scored = self.score_jobs(self.active_jobs(), profile)
        for job, fs in scored:
            fits.upsert(job.fingerprint, fs)
        self.s.commit()
        return len(scored)

    def labelled(self, fb: dict[str, Feedback] | None = None) -> list[tuple[Job, FitScore, int]]:
        """Your choices so far: jobs you saved or applied to (1) and jobs marked Not for me
        (0), each with its stored fit."""
        fb = active_feedback(self.s) if fb is None else fb
        impl = f"{self.scorer.name}@{self.scorer.version}"
        liked = {a.job_fingerprint for a in ApplicationRepo(self.s).list()}
        labels = {**{fp: 0 for fp in fb}, **{fp: 1 for fp in liked}}
        jobs = JobRepo(self.s).get_many(list(labels))
        fits = FitScoreRepo(self.s)
        out = []
        for fp, y in labels.items():
            if fp in jobs and (f := fits.get(fp, impl)) is not None:
                out.append((jobs[fp], f, y))
        return out

    def personal_model(self, fb: dict[str, Feedback] | None = None) -> PersonalModel | None:
        return train(self.labelled(fb))

    def response_predictor(self) -> ResponsePredictor | None:
        """Configured predictor fitted on your tracker history; None if not installed."""
        try:
            pred: ResponsePredictor = _make(
                "response_predictor", self.cfg.modules.response_predictor
            )
        except registry.PluginNotFound:
            return None
        impl = f"{self.scorer.name}@{self.scorer.version}"
        fits = FitScoreRepo(self.s)
        apps = ApplicationRepo(self.s).list()
        jobs = JobRepo(self.s).get_many([a.job_fingerprint for a in apps])
        pred.fit(
            [
                (a, jobs[a.job_fingerprint], fits.get(a.job_fingerprint, impl))
                for a in apps
                if a.job_fingerprint in jobs
            ]
        )
        return pred

    # ---- run ----------------------------------------------------------------
    def run(self) -> CrawlResult:
        res = CrawlResult(run_id=str(uuid.uuid4()))
        self._families = set()
        self.families()
        run_row = CrawlRunRow(id=res.run_id, started_at=utcnow(), errors={})
        self.s.add(run_row)
        self.s.commit()  # visible as "running" while the crawl is in progress
        self._run_row = run_row
        try:
            return self._run(res, run_row)
        except Exception as e:
            # never leave a run looking "running" forever: record how it ended
            log.exception("crawl failed")
            self.s.rollback()
            row = self.s.get(CrawlRunRow, res.run_id)
            if row is not None:
                row.finished_at = utcnow()
                row.errors = {**res.errors, "crawl": f"{type(e).__name__}: {e}"[:300]}
                self.s.commit()
            raise

    def _run(self, res: CrawlResult, run_row: CrawlRunRow) -> CrawlResult:
        raws, ok_sources = self.fetch(res)

        jobs: list[Job] = []
        labelled: list[Job] = []  # software jobs with listed pay, wanted or not
        for r in raws:
            try:
                job = self.enrich(self.normalizer.normalize(r))
            except Exception as e:
                res.errors[f"normalize:{r.source}:{r.external_id}"] = str(e)
                continue
            if self.wanted(job):
                jobs.append(job)
            elif job.salary and job.title_family:
                labelled.append(job)
        res.kept = len(jobs)
        if self.salary:
            try:
                history = self.training_rows()
                jobs = self.estimate_salaries(jobs, labelled + history)
            except Exception as e:
                log.exception("salary estimation failed")
                res.errors["salary_estimator"] = f"{type(e).__name__}: {e}"

        repo = JobRepo(self.s)
        existing = repo.get_many([j.fingerprint for j in jobs])
        merged = self.deduper.dedupe(jobs, existing)
        now = utcnow()
        for job in merged:
            prev = existing.get(job.fingerprint)
            job = job.model_copy(
                update={
                    "first_seen": prev.first_seen if prev else now,
                    "last_seen": now,
                    "active": True,
                }
            )
            if repo.upsert(job):
                res.discovered += 1
                self.bus.publish(JobDiscovered(fingerprint=job.fingerprint, source=job.sources[0]))
            else:
                res.updated += 1
                self.bus.publish(JobUpdated(fingerprint=job.fingerprint))

        # Only expire jobs when every source succeeded, otherwise outages look like closures.
        if not res.errors and ok_sources:
            res.deactivated = repo.mark_inactive_except({j.fingerprint for j in merged})

        self._progress(step="scoring")
        try:
            res.scored = self.score_all()
        except Exception as e:
            log.exception("scoring failed")
            res.errors["fit_scorer"] = f"{type(e).__name__}: {e}"
        run_row.finished_at = utcnow()
        run_row.progress = {**(run_row.progress or {}), "step": "done"}
        run_row.discovered, run_row.updated, run_row.errors = (
            res.discovered,
            res.updated,
            res.errors,
        )
        self.s.commit()
        self.bus.publish(
            CrawlCompleted(
                run_id=res.run_id, discovered=res.discovered, updated=res.updated, errors=res.errors
            )
        )
        return res


__all__ = ["Country", "CrawlPipeline", "CrawlResult", "build_queries"]
