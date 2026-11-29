# Architecture

JobRadar is a **modular monorepo**. Each feature is its own package that implements one
contract from `jobradar_core.contracts` and registers itself through a Python entry point.
`config.yaml` picks the implementation for each module, so you can upgrade, A/B test or
replace any single piece (e.g. a v2 fit scorer) without touching the others.

## Module map

Solid arrows are direct calls through the plugin registry. Dashed arrows are domain events.
Every package depends on `core`, which is left out of the diagram for readability.

```mermaid
flowchart TB
  subgraph APPS["apps/"]
    WEB["web (Next.js)"]
    API["api (FastAPI)"]
    WORKER["worker (scheduler + queue)"]
  end

  CFG[/"config.yaml"/] --> ORCH
  WEB -->|REST| API
  WORKER -->|cron: weekly crawl| ORCH
  API --> ORCH

  subgraph INGEST["Ingestion pipeline"]
    ORCH["orchestrator"]
    TAX["title-taxonomy"]
    subgraph SRC["sources"]
      S1["sources-ats<br/>greenhouse·lever·ashby·workable"]
      S2["sources-mcf"]
      S3["sources-boards<br/>jobstreet·glints·hiredly·nodeflair"]
      S4["sources-jobspy<br/>linkedin·indeed (opt-in)"]
    end
    NORM["normalizer"]
    DEDUP["dedupe"]
  end

  subgraph ENRICH["Enrichment & scoring"]
    SKILL["skill-extractor"]
    SAL["salary-estimator"]
    FIT["fit-score<br/>rule · embedding · llm · ensemble"]
  end

  subgraph TRACK["Tracking & analytics"]
    TRK["tracker<br/>state machine"]
    RESP["response-predictor"]
    MKT["market-analytics"]
    PERS["personal-analytics"]
  end

  subgraph APPLY["Resume & apply"]
    RES["resume<br/>parser · tailor · renderer"]
    APA["apply-assist<br/>cover letter · answers"]
  end

  subgraph PREP["Interview prep"]
    DOS["company-dossier"]
    QB["question-bank<br/>web-sourced + generated"]
    PLAN["prep-planner<br/>2-week plan · weekly routine · ICS"]
  end

  LLM["llm<br/>claude · openai · ollama"]
  DB[("storage<br/>postgres + pgvector")]

  ORCH --> TAX -->|expanded queries| SRC
  SRC -->|RawJob| NORM --> DEDUP --> SKILL --> SAL --> FIT --> DB
  SAL -. trains on listed salaries .-> DB

  RES -->|Profile| FIT
  API --> TRK & RES & APA & MKT & PERS & PLAN
  TRK --> DB
  TRK -. StatusChanged .-> RESP
  TRK -. StatusChanged .-> PERS
  TRK -. "StatusChanged(Interviewing)" .-> PLAN
  ORCH -. JobDiscovered .-> MKT
  PLAN --> DOS & QB
  APA --> RES

  TAX & SKILL & SAL & FIT & RES & APA & DOS & QB & PLAN -.-> LLM
```

## Rules

1. A feature module depends on `jobradar-core` only, never on another feature module.
2. Cross-module reactions go through events (`jobradar_core.events`), e.g.
   `tracker` publishes `StatusChanged(to=interviewing)` and `prep-planner` subscribes.
3. Each module owns its tables, prefixed with the module name, and its own migration branch
   (ADR 0003).
4. Results store `impl_name@version`, so outputs from different implementations can be
   compared and recomputed.
5. Every implementation passes the shared contract checks in `jobradar_core.testing`.

## Crawl pipeline

| Stage | Contract | Default impl | Status |
|---|---|---|---|
| Title expansion | `TitleExpander` | `taxonomy` | ✅ |
| Fetch | `JobSource` | `greenhouse`, `lever`, `ashby`, `mycareersfuture` | ✅ |
| Normalise | `Normalizer` | `default` | ✅ |
| Skills | `SkillExtractor` | `keyword` | ✅ |
| Salary estimate | `SalaryEstimator` | `gbm` (calibrated), `median` | ✅ |
| Dedupe | `Deduper` | `fingerprint` | ✅ |
| Fit score | `FitScorer` | `rule` (later `ensemble`) | ✅ |

The orchestrator isolates failures: if one source fails, its error is recorded and the
rest of the run continues. Jobs are only marked expired when every source succeeded, so
an outage never looks like a wave of closed jobs.

## Adding a module

```bash
uv run scripts/new_module.py fit-score --kind fit_scorer --impl rule --cls RuleScorer
uv sync --all-packages
```

## Package map (as built)

| Package | Implements | Plugins (`config.yaml` name) |
|---|---|---|
| `core` | models, config, contracts, events, registry, contract tests | – |
| `storage` | SQLAlchemy tables, repositories, Alembic migrations | – |
| `orchestrator` | crawl pipeline, scoring stage, profile from resume | – |
| `sources/sources-ats` | `JobSource` | `greenhouse`, `lever`, `ashby` |
| `sources/sources-mcf` | `JobSource` | `mycareersfuture` |
| `sources/sources-jobspy` | `JobSource` (opt-in, optional extra) | `linkedin`, `indeed` |
| `title-taxonomy` | `TitleExpander` | `taxonomy` |
| `normalizer` | `Normalizer` | `default` |
| `dedupe` | `Deduper` | `fingerprint` |
| `skill-extractor` | `SkillExtractor` | `keyword` |
| `salary-estimator` | `SalaryEstimator` | `gbm`, `median` |
| `fit-score` | `FitScorer` | `rule` |
| `tracker` | application state machine | – |
| `llm` | `LLMProvider` | `claude`, `openai`, `ollama`, `fake` |
| `resume` | parse / tailor / render | – |
| `apply-assist` | cover letter, answers, checklist | – |
| `analytics` | market + personal reports, `ResponsePredictor` | `heuristic`, `learned` |

In the module map, `market-analytics`, `personal-analytics` and `response-predictor` all
live in the single `analytics` package. They're small and share inputs, so they can be
split later if one grows.
