#!/bin/sh
# Runs once, when the PostgreSQL data volume is first initialised
# (docker-entrypoint-initdb.d). Creates the same least-privilege layout as
# scripts/localdb.py:
#   exampilot_owner  owns the database and runs migrations (DDL)
#   exampilot_app    used by the API at runtime (SELECT/INSERT/UPDATE/DELETE only)
# Passwords come from the environment and are passed to psql as variables,
# which quotes them safely (:'name').
# The official entrypoint *sources* init scripts that are not executable, so
# everything runs in a subshell: shell options and variables cannot leak
# into the entrypoint, and a failure still aborts initialisation.
(
set -eu

: "${EXAMPILOT_DB_OWNER_PASSWORD:?EXAMPILOT_DB_OWNER_PASSWORD must be set}"
: "${EXAMPILOT_DB_APP_PASSWORD:?EXAMPILOT_DB_APP_PASSWORD must be set}"

psql -v ON_ERROR_STOP=1 \
    --username "$POSTGRES_USER" --dbname postgres \
    -v owner_password="$EXAMPILOT_DB_OWNER_PASSWORD" \
    -v app_password="$EXAMPILOT_DB_APP_PASSWORD" \
    -v dbname="$POSTGRES_DB" <<'EOSQL'
CREATE ROLE exampilot_owner LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'owner_password';
CREATE ROLE exampilot_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'app_password';
ALTER DATABASE :"dbname" OWNER TO exampilot_owner;
REVOKE ALL ON DATABASE :"dbname" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"dbname" TO exampilot_owner, exampilot_app;
EOSQL

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'EOSQL'
ALTER SCHEMA public OWNER TO exampilot_owner;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO exampilot_app;
ALTER DEFAULT PRIVILEGES FOR ROLE exampilot_owner IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO exampilot_app;
ALTER DEFAULT PRIVILEGES FOR ROLE exampilot_owner IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO exampilot_app;
EOSQL
)
