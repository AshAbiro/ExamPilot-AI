# Deployment strategy

No hosting has been chosen or paid for yet. This describes the target
shape and the container setup that exists today.

## Target shape

- **API**: the container image from `infrastructure/docker/backend.Dockerfile`
  (Python 3.12 slim, non-root UID 10001, health check on `/health`, JSON
  logs, `EXAMPILOT_ENVIRONMENT=production` by default) on any container
  platform, behind a TLS-terminating proxy or load balancer that also
  provides rate limiting.
- **Database**: managed PostgreSQL 17 with automated backups,
  point-in-time recovery and private networking. Two roles as in
  development (owner for migrations, app for runtime).
- **Migrations**: a one-shot job (`alembic -c backend/alembic.ini upgrade
  head`) using the owner role, run **before** the new API version receives
  traffic. Rollouts wait for `/ready` = 200 (it checks the database is at
  the code's expected revision).
- **Secrets**: from the platform's secrets manager into environment
  variables. Never baked into images; `.dockerignore` excludes `.env`.
- **Configuration checks**: in production the API refuses to start with
  wildcard/http CORS origins, weak or placeholder DB passwords, the mock AI
  provider, or DEBUG logging. Docs pages are off unless enabled.

## Local container stack (docker-compose.yml)

Services: `db` (`pgvector/pgvector:pg17`), `migrate` (one-shot), `api`
(published on `127.0.0.1:8000` only).

```powershell
.venv\Scripts\python.exe scripts\bootstrap_env.py   # if .env does not exist yet
docker volume create exampilot_pgdata               # once
docker compose up -d --build
docker compose run --rm migrate python -m app.cli seed-dev   # optional development data
docker compose ps
docker compose logs -f api
docker compose stop                                  # or scripts/stop.ps1 -Docker
```

Protections:

- The data volume is **external**: compose never creates or deletes it, so
  `docker compose down -v` leaves the data intact (CI checks this).
  Deleting it requires `docker volume rm exampilot_pgdata`; do that only
  after a verified backup.
- PostgreSQL publishes **no** port and is on an `internal` network.
- The API container runs read-only, as non-root, without capabilities,
  with `no-new-privileges`.
- First start runs `infrastructure/docker/postgres/init/10-roles.sh` to
  create the owner and app roles from `.env` passwords. It runs only when
  the volume is empty; changing passwords later needs `ALTER ROLE`.

**Not yet verified locally**: Docker is not installed on the development
machine. The `docker` CI workflow exercises all of the above once the
repository is pushed.

## Backups and restore

Logical backups with `pg_dump` (custom format), written inside the `db`
container and copied out, so no port has to be published and no shell
re-encodes the binary output:

```powershell
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
New-Item -ItemType Directory -Force backups | Out-Null
docker compose exec -T db pg_dump -U postgres -d exampilot -Fc -f /tmp/exampilot.dump
docker compose cp db:/tmp/exampilot.dump "backups/exampilot-$stamp.dump"
docker compose exec -T db rm /tmp/exampilot.dump
```

Restore into the stack (stops the API first; existing objects are replaced):

```powershell
docker compose stop api
docker compose cp "backups/exampilot-<stamp>.dump" db:/tmp/restore.dump
docker compose exec -T db pg_restore -U postgres -d exampilot --clean --if-exists --no-owner --role=exampilot_owner /tmp/restore.dump
docker compose start api
```

### Scripts and the restore drill

On Linux and macOS (or Git Bash on Windows), these scripts do the same jobs
with more checks:

- `infrastructure/scripts/backup.sh [file]` writes a custom-format dump and
  a `.sha256` file. It refuses to overwrite an existing file and fails if
  the dump contains no table data.
- `infrastructure/scripts/restore.sh <file> <new_db>` checks the checksum,
  then restores into a **new** database. It refuses to use a name that
  already exists. Pointing the API at the restored copy is a separate,
  deliberate step.
- `infrastructure/scripts/restore_drill.sh` backs up, restores into a new
  `exampilot_restore_drill_<time>` database, and compares the migration
  version and the row count of every table. Any difference fails the drill.

The Docker CI workflow runs the drill on every change to the backend or
these scripts, against a throwaway stack seeded with development data.

For the Docker-free local database, use the same commands with the binaries
in `.localdb\pgsql\bin` (`pg_dump -h 127.0.0.1 -p 54329 -U exampilot_owner ...`).

`backups/` is git-ignored. Test restores regularly: a backup that has never
been restored is not a backup. Managed databases in production should use
the provider's automated backups plus periodic logical exports.

## Migration safety

- Back up before migrating a shared database.
- Migrations must be backwards compatible with the running version during
  a rollout (expand → migrate → contract).
- Downgrades exist for development; in production prefer a new forward
  migration over downgrading.

## Release checklist (future)

TLS, rate limiting, auth (Phase 1.9), monitoring and alerting, backup
restore test, privacy notice, app store signing. Tracked in
[ROADMAP.md](ROADMAP.md).
