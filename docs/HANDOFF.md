# Overnight handoff: 29–30 Nov 2026

You went to sleep after Phase 0. This file says what got built, what I decided on your
behalf, and what needs **you**.

## TL;DR

- **Phases 1, 2, 3 and 5 are done.** Each one passed CI on GitHub before the next started.
  Phase 4 (interview prep) and Phase 6 (polish/spin-outs) are left for after your review,
  as planned.
- A real crawl works: **~5,900 postings fetched, ~290 relevant kept and scored** (Lead /
  Staff / Head roles in MY + SG). About half have listed salaries; the rest get calibrated
  estimates (SG only, see below).
- **Two things need your decision:** (1) how to cover **Malaysian job boards** (JobStreet,
  Hiredly), and (2) adding an **LLM key** so you can try resume tailoring and cover letters.

## What shipped

| Phase | Commit | Compare | Highlights |
|---|---|---|---|
| 1 MVP | `087de4e`, `6ce9f92` | [diff](https://github.com/doptster/jobradar/compare/ec3f46f...6ce9f92) | Greenhouse/Lever/Ashby + MyCareersFuture sources, title taxonomy (IC ↔ management ladders), normalizer (FX → monthly MYR), dedupe, rule fit score with reasons, tracker state machine, dashboard: filters, job detail, Kanban |
| 2 | `ec2bf79` | [diff](https://github.com/doptster/jobradar/compare/6ce9f92...ec2bf79) | Calibrated salary estimator, opt-in LinkedIn/Indeed adapter, Bybit KL |
| 3 | `d030478` | [diff](https://github.com/doptster/jobradar/compare/ec2bf79...d030478) | LLM providers (Claude default / OpenAI / Ollama), resume parse + grounded tailoring + print-to-PDF, assisted apply pack |
| 5 | `e58bb5f` | [diff](https://github.com/doptster/jobradar/compare/d030478...e58bb5f) | Market + personal analytics dashboard, response-likelihood model |

**Tags:** this environment can't push git tags (the proxy blocks it). If you want them
on GitHub, run:

```bash
git tag phase-1 6ce9f92 && git tag phase-2 ec2bf79 && git tag phase-3 d030478 && git tag phase-5 e58bb5f && git push --tags
```

## Try it

```bash
cp config/config.example.yaml config/config.yaml   # edit titles/levels/salary/watchlist
cp .env.example .env                               # add ANTHROPIC_API_KEY for tailoring
docker compose up -d --build                       # http://localhost:3000
docker compose exec worker jobradar crawl          # first crawl (~3 min)
```

Then go to **Resume**, upload your PDF (it improves fit scores), open a job, and choose
**Tailor & apply**.

## Decisions I made (easy to change)

- **Default watchlist (19 boards)**: I probed ~200 company names against the public ATS
  APIs and kept the ones with active MY/SG/APAC roles: bybit, stripe, binance, okx, xendit,
  thunes, agoda, airbnb, coinbase, datadog, twilio, okta, mongodb, elastic, gitlab (Greenhouse);
  ninjavan, crypto, nium (Lever); airwallex, notion (Ashby). Edit it in `config.yaml`.
- **Relevance rules**: a bare "Engineer" or "Engineering Manager" title must show software
  evidence in the JD. This dropped semiconductor, construction and AV roles that
  MyCareersFuture is full of. A remote role outside MY/SG counts only if it's open to
  APAC or globally.
- **Salary estimates are not made for Malaysia**: almost all labelled salaries come from
  MyCareersFuture (SG). Extrapolating SG pay to KL gave unrealistic numbers (MYR 54–74k for
  a KL Principal), so MY jobs show "Salary not listed" until MY training data exists.
  Measured on real SG data (5-fold CV): median error **20%** (median baseline 28%), and
  the P25–P75 band holds the true salary **54%** of the time (target ≈50%). Confidence shows
  as "medium", not "high", on purpose.
- **Resume PDF** is rendered as print-ready HTML (browser "Save as PDF") instead of a
  server PDF library. There are no system dependencies, and the output is ATS-friendly.
- **Tailoring never fabricates silently**: any suggestion that adds numbers, names or
  skills not found in your resume is flagged ⚠ and left unchecked by default.
- **Response chance** is a labelled rough prior until you have ~20 outcomes in the
  tracker, then it becomes a logistic regression on your own history.
- **Default LLM**: Claude Opus 5.5 with server-side refusal fallbacks enabled.
  `llm.provider: ollama` runs fully local.

## Needs your decision

1. **Malaysian boards (JobStreet, Hiredly, Glints).** Only Bybit has MY engineering roles on
   a public ATS, so MY coverage is thin (24 of 290 jobs). JobStreet has no public API.
   Reading it means scraping its private web API, which its Terms of Service forbid, and
   I was blocked from even probing it. Options:
   - **a) Email alerts (recommended):** set up JobStreet/LinkedIn job alerts and let JobRadar
     parse the alert emails from Gmail. That's legitimate, low-risk, and gets MY coverage.
   - **b) Opt-in scraper** like the LinkedIn one: off by default, used at your own risk.
   - **c) Skip it** and rely on ATS + MyCareersFuture + manual "add job by URL" (not built yet).
2. **LLM key**: add `ANTHROPIC_API_KEY` to `.env` to try tailoring, cover letters and LLM
   resume structuring. Without a key, those fall back to keyword coverage only.
3. **Phase 4 (interview prep)**: OK to start? It needs your judgement on which sources the
   "real past questions" should come from (e.g. Glassdoor and LeetCode Discuss have ToS
   limits; public engineering blogs and GitHub question banks are fine).

## Known gaps

- The weekly market chart is front-loaded: older postings were never seen, so trends become
  meaningful after a few weekly crawls.
- Docker images build in CI, but I couldn't run `docker compose up` here (no Docker
  daemon). The API/worker/web were run directly and tested against a live crawl.
- The Kanban uses a "Move to…" select, not drag and drop.
- There's no auth. It's designed as single-user self-hosted; don't expose it to the
  internet as is.
- `HANDOFF.md` screenshots aren't in the repo. Phase 6 adds a demo seed + screenshots for
  the README.
