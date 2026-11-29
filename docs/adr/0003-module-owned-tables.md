# ADR 0003: Where module data lives

- **Status:** accepted (revised in Phase 1)
- **Context:** Modules must evolve independently, including their storage. Giving every
  module its own Alembic branch costs a lot for modules that are pure computations.
- **Decision:**
  - **Pure-compute modules** (fit-score, salary-estimator, taxonomy…) own no tables.
    `jobradar-storage` persists their *outputs* in result tables keyed by `impl@version`
    (e.g. `fit_scores`). That lets versions coexist, be compared and be recomputed.
  - **Stateful modules** (e.g. a future prep-planner with progress tracking) may add tables
    prefixed with their name in their own Alembic branch, registered through
    `version_locations`.
  - Modules never import each other's storage. They read core data through
    `jobradar_storage` repositories.
- **Consequences:** Most modules stay dependency-free, and swapping a scorer needs no
  migration. Stateful modules keep the option to own their schema.
