#!/usr/bin/env bash
# Backup and restore drill: dump the live database, restore it into a new
# database, and check that every table has the same number of rows and the
# same migration version. Used by CI on a throwaway stack; safe to run on a
# real stack (it only adds a database named exampilot_restore_drill_<time>).
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
workdir="$(mktemp -d)"
dump="$workdir/drill.dump"
target="exampilot_restore_drill_$(date -u +%Y%m%d%H%M%S)"

"$here/backup.sh" "$dump"
"$here/restore.sh" "$dump" "$target"

counts() {
  docker compose exec -T db psql -v ON_ERROR_STOP=1 -U postgres -d "$1" -tA <<'SQL'
SELECT 'alembic_version=' || version_num FROM alembic_version;
SELECT format('%s=%s', relname, n)
FROM (
  SELECT c.relname,
         (xpath('/row/n/text()',
                query_to_xml(format('SELECT count(*) AS n FROM public.%I', c.relname),
                             false, true, '')))[1]::text AS n
  FROM pg_class c JOIN pg_namespace ns ON ns.oid = c.relnamespace
  WHERE ns.nspname = 'public' AND c.relkind = 'r'
) t
ORDER BY relname;
SQL
}

counts exampilot > "$workdir/source.txt"
counts "$target" > "$workdir/restored.txt"
if ! diff -u "$workdir/source.txt" "$workdir/restored.txt"; then
  echo "Restore drill FAILED: the restored copy differs" >&2
  exit 1
fi
tables="$(grep -vc '^alembic_version=' "$workdir/source.txt")"
rows="$(grep -v '^alembic_version=' "$workdir/source.txt" | awk -F= '{s += $2} END {print s}')"
echo "Restore drill passed: $tables tables, $rows rows, $(head -1 "$workdir/source.txt")"
echo "Drill copy left in database $target (remove it when no longer needed)."
