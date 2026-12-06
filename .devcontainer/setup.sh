#!/usr/bin/env bash
# Runs once when the codespace is created: install, then build the web app.
set -euo pipefail
cd "$(dirname "$0")/.."
python -m pip install --quiet --user uv
export PATH="$HOME/.local/bin:$PATH"
uv sync --all-packages --frozen
[ -f config/config.yaml ] || cp config/config.example.yaml config/config.yaml
mkdir -p data/logs
origin=""
if [ -n "${CODESPACE_NAME:-}" ]; then
  origin="${CODESPACE_NAME}-3000.${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN:-app.github.dev}"
fi
(cd apps/web && npm ci --no-audit --no-fund && JOBRADAR_ALLOWED_ORIGINS="$origin" npm run build \
  && (git rev-parse HEAD > .next/jobradar_head || true))
echo "JobRadar is installed."
