#!/usr/bin/env bash
# Back up the Compose stack's database to a custom-format dump.
#
#   infrastructure/scripts/backup.sh [output-file]
#
# Writes the dump and a .sha256 file next to it, then checks the dump can be
# read. It never changes the database. Keep backups off the database host and
# treat them as personal data (they contain learner accounts).
set -euo pipefail

out="${1:-backups/exampilot-$(date -u +%Y%m%dT%H%M%SZ).dump}"
mkdir -p "$(dirname "$out")"
if [ -e "$out" ]; then
  echo "Refusing to overwrite $out" >&2
  exit 1
fi

# Dump to a file inside the container and copy it out, so no shell pipe
# handles the binary stream.
tmp="/tmp/backup-$$.dump"
docker compose exec -T db pg_dump -U postgres -d exampilot --format=custom -f "$tmp"
entries="$(docker compose exec -T db pg_restore --list "$tmp" | grep -c ' TABLE DATA ' || true)"
docker compose cp "db:$tmp" "$out"
docker compose exec -T db rm -f "$tmp"
if [ "${entries:-0}" -eq 0 ]; then
  echo "The dump at $out contains no table data" >&2
  exit 1
fi
sha256sum "$out" > "$out.sha256"
echo "Backup written to $out ($entries tables with data)"
