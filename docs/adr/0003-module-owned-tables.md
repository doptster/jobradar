# ADR 0003: Modules own their tables

- **Status:** accepted
- **Context:** Modules must evolve independently, including their storage.
- **Decision:** `jobradar-storage` holds only the core tables (`jobs`, `applications`,
  `status_transitions`, `crawl_runs`). A feature module that needs storage creates tables
  prefixed with its name (e.g. `fit_scores`) in its own Alembic branch. It registers that
  branch through `version_locations`. Modules read core data only through
  `jobradar_storage` repositories.
- **Consequences:** Dropping or replacing a module never needs a migration in another one.
