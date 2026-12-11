#!/usr/bin/env bash
# Restore a dump into a NEW database in the Compose stack.
#
#   infrastructure/scripts/restore.sh <dump-file> <new-database-name>
#
# Never restores over an existing database: switching the API to the
# restored copy is a separate, deliberate step (see docs/OPERATIONS.md).
set -euo pipefail

dump="${1:?usage: restore.sh <dump-file> <new-database-name>}"
target="${2:?usage: restore.sh <dump-file> <new-database-name>}"

if ! [[ "$target" =~ ^[a-z][a-z0-9_]{0,62}$ ]]; then
  echo "Database names are lower-case letters, digits and underscores" >&2
  exit 1
fi
if [ -f "$dump.sha256" ]; then
  sha256sum --check --status "$dump.sha256" || { echo "Checksum mismatch for $dump" >&2; exit 1; }
fi
exists="$(docker compose exec -T db psql -U postgres -tAc \
  "SELECT 1 FROM pg_database WHERE datname = '$target'")"
if [ "$exists" = "1" ]; then
  echo "Database $target already exists; choose a new name" >&2
  exit 1
fi

docker compose exec -T db createdb -U postgres --owner=exampilot_owner "$target"
docker compose exec -T db psql -v ON_ERROR_STOP=1 -U postgres -d postgres -c \
  "REVOKE ALL ON DATABASE \"$target\" FROM PUBLIC; GRANT CONNECT ON DATABASE \"$target\" TO exampilot_owner, exampilot_app;"
tmp="/tmp/restore-$$.dump"
docker compose cp "$dump" "db:$tmp"
docker compose exec -T db pg_restore -U postgres -d "$target" --exit-on-error "$tmp"
docker compose exec -T db rm -f "$tmp"
echo "Restored $dump into $target"
