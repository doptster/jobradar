#!/usr/bin/env bash
# One-command setup for JobRadar on macOS / Linux (Windows: scripts/setup.ps1).
#
#   ./scripts/setup.sh
#
# 1. Checks Docker is installed and running.
# 2. Creates config/config.yaml and .env from the examples (kept if they already exist).
# 3. Asks for a password and the optional keys. They are written to .env only, never shown
#    on screen and never sent anywhere. Press Enter to skip or keep the current value.
# 4. Builds and starts JobRadar, waits until it answers, and prints the address.
# Safe to run again: it keeps your settings and data, and rebuilds after a `git pull`.
set -euo pipefail

cd "$(dirname "$0")/.."

say() { printf '\033[1m%s\033[0m\n' "$*"; }
die() { printf '\033[31m%s\033[0m\n' "$*" >&2; exit 1; }

# ---- 1. Docker -------------------------------------------------------------------------
command -v docker >/dev/null 2>&1 ||
  die "Docker isn't installed. Get Docker Desktop (Mac) or Docker Engine (Linux): https://docs.docker.com/get-docker/"
docker compose version >/dev/null 2>&1 ||
  die "Docker Compose v2 is missing ('docker compose'). Update Docker, then run this again."
docker info >/dev/null 2>&1 ||
  die "Docker is installed but not running. Start Docker Desktop (or 'sudo systemctl start docker') and run this again."

# ---- 2. Config files -------------------------------------------------------------------
if [ ! -f config/config.yaml ]; then
  cp config/config.example.yaml config/config.yaml
  say "Created config/config.yaml (defaults; you'll set your preferences in the app)."
fi
if [ ! -f .env ]; then
  cp .env.example .env
  say "Created .env"
fi
chmod 600 .env
mkdir -p data

# get_env KEY: the current value in .env (empty if unset), without surrounding quotes
get_env() {
  awk -v k="$1" 'index($0, k "=") == 1 { v = substr($0, length(k) + 2) }
    END { if (v ~ /^'"'"'.*'"'"'$/) v = substr(v, 2, length(v) - 2); print v }' .env
}

# set_env KEY VALUE: replace or append KEY='VALUE' in .env (the value never reaches the screen).
# Single quotes stop Docker Compose from reading $ or # inside the value.
set_env() {
  local tmp
  tmp="$(mktemp)"
  KEY="$1" VAL="'$2'" awk '
    BEGIN { k = ENVIRON["KEY"]; v = ENVIRON["VAL"]; done = 0 }
    index($0, k "=") == 1 { print k "=" v; done = 1; next }
    { print }
    END { if (!done) print k "=" v }
  ' .env >"$tmp"
  cat "$tmp" >.env
  rm -f "$tmp"
}

# ask_secret KEY PROMPT: hidden input; Enter keeps the current value
ask_secret() {
  local key="$1" prompt="$2" cur val
  cur="$(get_env "$key")"
  if [ -n "$cur" ]; then prompt="$prompt [set; Enter keeps it]"; else prompt="$prompt [Enter to skip]"; fi
  printf '%s: ' "$prompt"
  IFS= read -rs val || val=""
  printf '\n'
  case "$val" in *"'"*) die "$key can't contain a single quote ('). Run this again." ;; esac
  if [ -n "$val" ]; then set_env "$key" "$val"; fi
}

ask() { # ask PROMPT DEFAULT -> echoes the answer
  local val
  printf '%s [%s]: ' "$1" "$2" >&2
  IFS= read -r val || val=""
  printf '%s' "${val:-$2}"
}

# ---- 3. Where it runs, password and keys -------------------------------------------------
echo
say "Where will JobRadar run?"
echo "  1) This computer only (default)"
echo "  2) This computer, and other devices on my home network (phone, laptop)"
echo "  3) A server with a domain name, over HTTPS"
mode="$(ask "Choose 1, 2 or 3" 1)"
case "$mode" in 1 | 2 | 3) ;; *) die "Please choose 1, 2 or 3." ;; esac

echo
say "Password (you type it in the browser; any user name works)"
if [ "$mode" = 1 ]; then
  echo "Optional when only this computer can reach JobRadar."
else
  echo "Required: other devices can reach JobRadar."
fi
ask_secret JOBRADAR_PASSWORD "Password"
if [ "$mode" != 1 ] && [ -z "$(get_env JOBRADAR_PASSWORD)" ]; then
  die "A password is required for options 2 and 3. Run this again and set one."
fi

profile=()
case "$mode" in
  1)
    set_env JOBRADAR_WEB_BIND 127.0.0.1
    set_env JOBRADAR_PUBLIC_URL http://localhost:3000
    ;;
  2)
    set_env JOBRADAR_WEB_BIND 0.0.0.0
    set_env JOBRADAR_PUBLIC_URL http://localhost:3000
    ;;
  3)
    set_env JOBRADAR_WEB_BIND 127.0.0.1
    domain="$(ask "Domain name (its DNS must point to this server)" "$(get_env JOBRADAR_DOMAIN)")"
    [ -n "$domain" ] || die "A domain name is needed for HTTPS."
    set_env JOBRADAR_DOMAIN "$domain"
    set_env JOBRADAR_PUBLIC_URL "https://$domain"
    profile=(--profile https)
    ;;
esac

echo
say "Optional keys (you can add them later in .env)"
echo "Anthropic API key: tailored resumes, cover letters, web search, interview prep."
ask_secret ANTHROPIC_API_KEY "ANTHROPIC_API_KEY"
echo "Gmail app password: reads job-alert and recruiter emails (read-only)."
echo "  Create one at Google Account > Security > 2-Step Verification > App passwords;"
echo "  enter your Gmail address later in the app under Settings > Email."
ask_secret JOBRADAR_IMAP_PASSWORD "JOBRADAR_IMAP_PASSWORD"

# ---- 4. Build and start ----------------------------------------------------------------
echo
say "Building and starting JobRadar (the first build takes a few minutes)..."
docker compose ${profile[@]+"${profile[@]}"} up -d --build

printf 'Waiting for JobRadar to start'
ok=""
for _ in $(seq 1 90); do
  if docker compose exec -T api python -c \
    "import urllib.request; urllib.request.urlopen('http://localhost:8000/health', timeout=2)" \
    >/dev/null 2>&1; then
    ok=1
    break
  fi
  printf '.'
  sleep 2
done
echo
[ -n "$ok" ] || die "JobRadar didn't start. See what went wrong with: docker compose logs api"

case "$mode" in
  1) url="http://localhost:3000" ;;
  2)
    ip="$(hostname -I 2>/dev/null | awk '{print $1}' || true)"
    [ -n "$ip" ] || ip="$(ipconfig getifaddr en0 2>/dev/null || true)"
    url="http://localhost:3000 (other devices: http://${ip:-this-computer-ip}:3000)"
    ;;
  3) url="https://$(get_env JOBRADAR_DOMAIN)" ;;
esac

echo
say "JobRadar is running: $url"
echo "Next: upload your resume, choose titles and preferences; the first crawl starts when you finish."
echo "The weekly crawl runs while Docker is running. Stop: docker compose stop  |  Update: git pull && ./scripts/setup.sh"
