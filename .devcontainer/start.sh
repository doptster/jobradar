#!/usr/bin/env bash
# Runs every time the codespace starts: API, scheduler (weekly crawl, email every 30 min)
# and the web app. Logs go to data/logs/. Your data stays in data/ (SQLite).
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/bin:$PATH"
export JOBRADAR_DB="sqlite:///$PWD/data/jobradar.db" JOBRADAR_CONFIG="$PWD/config/config.yaml"
export JOBRADAR_DATA_DIR="$PWD/data"
mkdir -p data/logs
# the codespace owner's Codespaces secret, if they made one (Settings > Email works too)
if [ -n "${GOOGLE_PASSWORD:-}" ] && [ -z "${JOBRADAR_IMAP_PASSWORD:-}" ]; then
  export JOBRADAR_IMAP_PASSWORD="$GOOGLE_PASSWORD"
fi
pkill -f "uvicorn jobradar_api" || true
pkill -f "jobradar schedule" || true
pkill -f "next start" || true
pkill -f next-server || true
sleep 1
uv run jobradar migrate > data/logs/migrate.log 2>&1
setsid nohup uv run uvicorn jobradar_api.main:app --host 127.0.0.1 --port 8000 > data/logs/api.log 2>&1 < /dev/null &
for _ in $(seq 60); do curl -fs -o /dev/null http://127.0.0.1:8000/docs && break; sleep 1; done
setsid nohup uv run jobradar schedule > data/logs/worker.log 2>&1 < /dev/null &
cd apps/web
# (re)build the web app when it's missing or older than the code (e.g. after `git pull`)
head="$(git rev-parse HEAD 2>/dev/null || echo none)"
if [ ! -f .next/BUILD_ID ] || [ "$(cat .next/jobradar_head 2>/dev/null)" != "$head" ]; then
  echo "Building the web app (a few minutes)..."
  npm ci --no-audit --no-fund > ../../data/logs/web-build.log 2>&1
  npm run build >> ../../data/logs/web-build.log 2>&1
  echo "$head" > .next/jobradar_head
fi
# forms (server actions) must be allowed from the codespace's own address
if [ -n "${CODESPACE_NAME:-}" ]; then
  # GitHub's forwarding rewrites the browser's Origin to localhost:3000, so allow that too
  export JOBRADAR_ALLOWED_ORIGINS="${CODESPACE_NAME}-3000.${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN:-app.github.dev},localhost:3000"
fi
JOBRADAR_API_URL=http://127.0.0.1:8000 setsid nohup npm start > ../../data/logs/web.log 2>&1 < /dev/null &
echo "JobRadar is starting on port 3000 (see the Ports tab)."
