# JobRadar: notes for Claude Code sessions

Self-hosted MY/SG job-search copilot. What was built and why is in `docs/HANDOFF.md`
(newest sections at the end); the architecture is in `README.md`.

## Ground rules (agreed with the owner)
- **No paid API key.** The owner won't buy an Anthropic key: every feature must work without
  one. Features that need a key stay optional and say so in the UI.
- **Assisted apply only.** Never submit applications or send emails/messages for the user.
- **Public feeds only.** Don't scrape sites whose terms forbid it (LinkedIn, JobStreet,
  Glassdoor, Indeed). Use public APIs/feeds, company ATS boards, or the user's alert emails.
- **Secrets** only in env vars, `.env` or the encrypted Settings box, never in code, chat,
  commits or logs.
- **The repo is public.** Never put personal data (resume, email, salary) in commits, fixtures
  or GitHub Actions runs. Test fixtures are synthetic or anonymised.
- Don't send the owner's personal details to external services.

## Workflow
- Work on `main`. `git pull` before starting; push only when all checks pass and CI is green.
- Rules as data (YAML) where possible; modules depend only on `jobradar-core`.
- Add tests for every change. Update `docs/HANDOFF.md` with a short section per change.

## Checks (all must pass)
```bash
uv sync --all-packages --frozen        # after adding a dependency: uv lock first
uv run ruff format -q . && uv run ruff check .
uv run mypy packages/*/src packages/sources/*/src apps/api/src apps/worker/src apps/mcp/src
uv run pytest -q -p no:cacheprovider
cd apps/web && npx tsc --noEmit && npx eslint src
```
- Ruff RUF001: write `×` instead of a literal × in strings.
- A stale `.mypy_cache` can give false errors; delete it and rerun.

## Running locally
- API: `uv run uvicorn jobradar_api.main:app --port 8000` with `JOBRADAR_DB` and
  `JOBRADAR_CONFIG` set; run `uv run jobradar migrate` first.
- Web: `cd apps/web && npm run build && npm start` with `JOBRADAR_API_URL=http://127.0.0.1:8000`.
  `next start` reads `next.config.ts` at runtime (e.g. `JOBRADAR_ALLOWED_ORIGINS`).
- Crawl: the Jobs page "Crawl now", or `uv run jobradar crawl`. Progress: `GET /crawl/runs`.
- The API returns UTC timestamps without a zone; the web app parses them as UTC.
