#!/usr/bin/env bash
# Back up JobRadar's database (jobs, your resume, tracker, notes, preferences) to
#   backups/jobradar-YYYYmmdd-HHMMSS.sql.gz
# and keep the newest 14. Run it by hand or from cron (see docs/SELF_HOSTING.md).
# Restore: see docs/SELF_HOSTING.md#backups
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p backups
out="backups/jobradar-$(date +%Y%m%d-%H%M%S).sql.gz"
docker compose exec -T db pg_dump --clean --if-exists -U jobradar jobradar | gzip >"$out.tmp"
mv "$out.tmp" "$out"
chmod 600 "$out"
# names sort by time; delete all but the newest 14
printf '%s\n' backups/jobradar-*.sql.gz | sort -r | tail -n +15 | while IFS= read -r old; do rm -f "$old"; done
echo "Saved $out ($(du -h "$out" | cut -f1))"
