# ADR 0001: Modular monorepo with entry-point plugins

- **Status:** accepted
- **Context:** Features such as fit scoring, salary estimation and sources will evolve at
  different speeds and will be rewritten several times. Some packages (the ATS scrapers and
  the salary estimator) should be publishable on their own later.
- **Decision:** Use one uv workspace. Each feature is a separate package. Contracts
  (`typing.Protocol`) live in `jobradar-core`. Implementations register through the entry
  point groups `jobradar.*`, and `config.yaml` selects them by name.
- **Consequences:** Packages can be swapped and spun out cheaply, and third parties can
  write plugins. The cost is some ceremony per module, which `scripts/new_module.py`
  reduces.
