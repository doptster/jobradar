# JobRadar

**A self-hosted, config-driven job search copilot.** It crawls company ATS boards and
regional job sites every week, expands your search beyond your current title, estimates
salaries that aren't listed, scores each job against your profile, tracks your applications,
tailors your resume and plans your interview prep.

It is generic: you describe yourself in one `config.yaml`, and nothing personal is
hard-coded.

> Status: **Phases 0–5 done**: crawling (ATS boards, MyCareersFuture, job-alert emails, opt-in web search), fit + interview chance, Apply-now picks, salary estimates, setup wizard, tracker with email suggestions, resume tailoring, assisted apply, interview prep and analytics. See the [roadmap](#roadmap).

## Why

| Pain | What JobRadar does |
|---|---|
| Re-running the same searches across MY/SG every week | A scheduled crawl across regions and sources |
| Only finding jobs that match your current title | Title expansion across levels and tracks (Senior, Staff, Principal, EM, Head of Eng…) |
| Listings spread across many sites, with no tracking | One deduplicated feed and a Kanban application tracker |
| No market insight | Supply/demand trends, skills, salary bands, your own funnel |
| Interview prep starts too late | An automatic 2-week plan, company dossier, question bank and weekly routine |
| Most listings hide the salary | A salary estimate with a confidence level, plus a filter that can include estimates |

## Architecture

Every feature is an **independent package** that implements one contract from
`jobradar_core.contracts` and is selected in `config.yaml`. That means any module (the fit
scorer, the salary model, a source…) can be upgraded or replaced on its own.
→ [docs/architecture.md](docs/architecture.md) · [ADRs](docs/adr)

![Module map](docs/architecture.svg)

```
apps/        api (FastAPI) · worker (CLI + scheduler) · web (Next.js)
packages/    core · storage · orchestrator · <feature modules…>
config/      config.example.yaml
```

## Quick start

You need [Docker](https://docs.docker.com/get-docker/) (Docker Desktop on Windows or Mac).

```bash
git clone https://github.com/doptster/jobradar && cd jobradar
./scripts/setup.sh        # Windows: powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

The script asks where JobRadar will run (this computer, your home network, or a server with
HTTPS), a password, and the optional keys. It writes them to `.env` only, then builds,
starts and prints the address. Open it, upload your resume, and the first crawl starts.

- Dashboard: http://localhost:3000. API docs: http://localhost:8000/docs (this computer only).
- The worker crawls on `schedule.crawl_cron` (Settings > Schedule), and catches up on a crawl
  missed while the computer was off. To crawl now: `docker compose exec worker jobradar crawl`.
- Running it on a PC vs a small cloud server, HTTPS, backups and updates:
  [docs/SELF_HOSTING.md](docs/SELF_HOSTING.md).
- **No setup on your computer:** run it in your browser with GitHub Codespaces (free monthly
  allowance): [docs/CODESPACES.md](docs/CODESPACES.md).

### Local development

```bash
uv sync --all-packages
uv run jobradar check-config -c config/config.example.yaml
uv run pytest
uv run uvicorn jobradar_api.main:app --reload
cd apps/web && npm install && npm run dev
```

### Add or replace a module

```bash
uv run scripts/new_module.py fit-score --kind fit_scorer --impl rule --cls RuleScorer
```

## Roadmap

- [x] **Phase 0:** monorepo, core contracts, plugin registry, storage and migrations, orchestrator, API, CLI, web shell, CI
- [x] **Phase 1:** ATS + MyCareersFuture sources, title taxonomy, normalizer, dedupe, rule fit score, tracker, job dashboard
- [x] **Phase 2:** calibrated salary estimator, opt-in LinkedIn/Indeed (JobSpy); JobStreet/Hiredly/Glints pending a ToS decision (see docs/HANDOFF.md)
- [x] **Phase 3:** resume PDF parsing, grounded per-job tailoring with invented-fact warnings, print-to-PDF, cover letter + answers (assisted apply)
- [x] **Phase 4:** 2-week prep plans (auto on Interviewing, .ics), weekly routine with spaced repetition, sourced question bank, generated Q&A, cited company dossier
- [x] **Phase 5:** market and personal analytics, response-likelihood model (heuristic → learned from your outcomes)
- [ ] **Phase 6:** spin out `jobradar-ats-sources` and `salary-estimator`, docs site, demo data

## Principles

- **Assisted apply only.** JobRadar prepares your application and you submit it
  ([ADR 0002](docs/adr/0002-assisted-apply-only.md)).
- **Respect sources.** Public APIs come first, with rate limits. LinkedIn and Indeed are
  opt-in.
- **Your data stays with you.** Everything is self-hosted, and LLM keys are read from env.

## License

MIT
