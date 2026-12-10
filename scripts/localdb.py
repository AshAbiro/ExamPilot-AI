"""Docker-free local PostgreSQL 17 for development and tests.

PostgreSQL binaries are located in this order:
  1. ``EXAMPILOT_PG_BIN`` (a directory containing pg_ctl/initdb),
  2. ``.localdb/pgsql/bin`` (Windows: installed by ``install-binaries``),
  3. ``pg_ctl`` found on PATH (e.g. Homebrew or apt packages on macOS/Linux).

On Windows, ``install-binaries`` downloads EnterpriseDB's official, code-signed
portable binaries (pinned version + SHA-256). Signed binaries matter on machines
with Smart App Control, which blocks unsigned DLLs such as plpgsql.dll.

Data lives in ``.localdb/`` (git-ignored). The server only listens on 127.0.0.1
and uses SCRAM-SHA-256 password authentication.

Usage:
    python scripts/localdb.py install-binaries   # Windows only, ~390 MB download
    python scripts/localdb.py init        # create the cluster (once)
    python scripts/localdb.py start       # start the server
    python scripts/localdb.py provision   # create/update roles and databases from .env
    python scripts/localdb.py status
    python scripts/localdb.py stop
    python scripts/localdb.py bin-dir     # print the PostgreSQL bin directory

``provision`` creates two roles mirroring production:
    exampilot_owner  owns the databases and runs migrations (DDL)
    exampilot_app    used by the API at runtime (SELECT/INSERT/UPDATE/DELETE only)
and two databases: ``exampilot`` and ``exampilot_test``.
"""

from __future__ import annotations

import argparse
import os
import secrets
import shutil
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import psycopg

REPO_ROOT = Path(__file__).resolve().parents[1]
LOCALDB_DIR = REPO_ROOT / ".localdb"
PGDATA = LOCALDB_DIR / "pgdata"
LOGFILE = LOCALDB_DIR / "postgres.log"
SUPERUSER = "postgres"
OWNER_ROLE = "exampilot_owner"
APP_ROLE = "exampilot_app"
DATABASES = ("exampilot", "exampilot_test")


EDB_VERSION = "17.12-1"
EDB_URL = (
    f"https://get.enterprisedb.com/postgresql/postgresql-{EDB_VERSION}-windows-x64-binaries.zip"
)
EDB_SHA256 = "a2cd8a774389347b70be7748ac4a37ef43cb6ee539c5fc3e85ae264b15e4a04c"
BUNDLED_BIN = LOCALDB_DIR / "pgsql" / "bin"


def bin_dir() -> Path:
    override = os.environ.get("EXAMPILOT_PG_BIN")
    candidates = [Path(override)] if override else []
    candidates.append(BUNDLED_BIN)
    on_path = shutil.which("pg_ctl")
    if on_path:
        candidates.append(Path(on_path).parent)
    for candidate in candidates:
        if (candidate / ("pg_ctl.exe" if os.name == "nt" else "pg_ctl")).exists():
            return candidate
    raise SystemExit(
        "PostgreSQL binaries not found. On Windows run: python scripts/localdb.py "
        "install-binaries. Elsewhere install PostgreSQL 17 or set EXAMPILOT_PG_BIN."
    )


def cmd_install_binaries(_env: dict[str, str]) -> int:
    if os.name != "nt":
        print("install-binaries is Windows-only; install PostgreSQL 17 with your package manager.")
        return 1
    if (BUNDLED_BIN / "pg_ctl.exe").exists():
        print(f"Binaries already installed at {BUNDLED_BIN}")
        return 0
    import hashlib  # noqa: PLC0415
    import tempfile  # noqa: PLC0415
    import urllib.request  # noqa: PLC0415
    import zipfile  # noqa: PLC0415

    LOCALDB_DIR.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="exampilot-pg-") as tmp:
        archive = Path(tmp) / "postgresql.zip"
        print(f"Downloading {EDB_URL} ...")
        with urllib.request.urlopen(EDB_URL, timeout=60) as response, archive.open("wb") as out:
            shutil.copyfileobj(response, out, length=1024 * 1024)
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        if digest != EDB_SHA256:
            print(f"SHA-256 mismatch: expected {EDB_SHA256}, got {digest}", file=sys.stderr)
            return 1
        dest = LOCALDB_DIR.resolve()
        keep = ("pgsql/bin/", "pgsql/lib/", "pgsql/share/")
        with zipfile.ZipFile(archive) as bundle:
            for info in bundle.infolist():
                if not info.filename.startswith(keep):
                    continue
                target = (dest / info.filename).resolve()
                if not target.is_relative_to(dest):
                    print(f"Refusing unsafe archive path: {info.filename}", file=sys.stderr)
                    return 1
                bundle.extract(info, dest)
    print(f"Installed PostgreSQL {EDB_VERSION} binaries to {BUNDLED_BIN}")
    return 0


def _exe(name: str) -> str:
    suffix = ".exe" if os.name == "nt" else ""
    return str(bin_dir() / f"{name}{suffix}")


def read_env_file() -> dict[str, str]:
    values: dict[str, str] = {}
    env_path = REPO_ROOT / ".env"
    if env_path.exists():
        for raw in env_path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            values[key.strip()] = value.strip().strip('"').strip("'")
    values.update({k: v for k, v in os.environ.items() if k.startswith("EXAMPILOT_")})
    return values


def _require(env: dict[str, str], key: str) -> str:
    value = env.get(key, "")
    if not value or value.startswith("__"):
        raise SystemExit(f"{key} is not set. Run scripts/bootstrap_env.py to create .env.")
    return value


def port(env: dict[str, str]) -> int:
    return int(env.get("EXAMPILOT_LOCALDB_PORT", "54329"))


def _run(args: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, check=check, text=True, capture_output=True)  # noqa: S603


def cmd_init(env: dict[str, str]) -> int:
    if (PGDATA / "PG_VERSION").exists():
        print(f"Cluster already initialised at {PGDATA}")
        return 0
    superuser_password = _require(env, "EXAMPILOT_DB_SUPERUSER_PASSWORD")
    LOCALDB_DIR.mkdir(exist_ok=True)
    pwfile = LOCALDB_DIR / f".pw-{secrets.token_hex(4)}"
    pwfile.write_text(superuser_password, encoding="utf-8")
    try:
        result = _run(
            [
                _exe("initdb"),
                "-D",
                str(PGDATA),
                "-U",
                SUPERUSER,
                "--auth=scram-sha-256",
                f"--pwfile={pwfile}",
                "--encoding=UTF8",
                "--no-locale",
            ],
            check=False,
        )
    finally:
        pwfile.unlink(missing_ok=True)
    if result.returncode != 0:
        print(result.stdout, result.stderr, file=sys.stderr)
        return result.returncode
    print(f"Initialised PostgreSQL cluster at {PGDATA}")
    return 0


def cmd_start(env: dict[str, str]) -> int:
    if not (PGDATA / "PG_VERSION").exists():
        print("Cluster not initialised. Run: python scripts/localdb.py init", file=sys.stderr)
        return 1
    status = _run([_exe("pg_ctl"), "-D", str(PGDATA), "status"], check=False)
    if status.returncode == 0:
        print("PostgreSQL is already running.")
        return 0
    # Output is NOT captured: the postmaster inherits the handles, so capturing
    # would block until the server exits. postgres writes to LOGFILE instead.
    # On Windows the server gets its own hidden console. If it shared the caller's
    # console, closing that terminal would make every new backend fail to start
    # (exception 0xC0000142, DLL initialisation failed).
    creationflags = 0
    startupinfo = None
    if sys.platform == "win32":
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startupinfo.wShowWindow = 0  # SW_HIDE
        creationflags = subprocess.CREATE_NEW_CONSOLE
    result = subprocess.run(  # noqa: S603
        [
            _exe("pg_ctl"),
            "-D",
            str(PGDATA),
            "-l",
            str(LOGFILE),
            "-o",
            f"-p {port(env)} -h 127.0.0.1",
            "-w",
            "-t",
            "60",
            "start",
        ],
        check=False,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=creationflags,
        startupinfo=startupinfo,
    )
    if result.returncode != 0:
        print(f"pg_ctl start failed (exit {result.returncode}). See {LOGFILE}", file=sys.stderr)
        return result.returncode
    print(f"PostgreSQL started on 127.0.0.1:{port(env)}")
    return 0


def cmd_stop(_env: dict[str, str]) -> int:
    status = _run([_exe("pg_ctl"), "-D", str(PGDATA), "status"], check=False)
    if status.returncode != 0:
        print("PostgreSQL is not running.")
        return 0
    result = _run([_exe("pg_ctl"), "-D", str(PGDATA), "-m", "fast", "-w", "stop"], check=False)
    print(result.stdout.strip() or result.stderr.strip())
    return result.returncode


def cmd_status(env: dict[str, str]) -> int:
    if not (PGDATA / "PG_VERSION").exists():
        print("not initialised")
        return 3
    result = _run([_exe("pg_ctl"), "-D", str(PGDATA), "status"], check=False)
    state = "running" if result.returncode == 0 else "stopped"
    print(f"{state} (data: {PGDATA}, port: {port(env)})")
    return 0 if result.returncode == 0 else 3


def _optional_bin_dir() -> Path | None:
    try:
        return bin_dir()
    except SystemExit:
        return None


def cmd_provision(env: dict[str, str]) -> int:
    # provision only needs a client connection, so it also works against an
    # external server (e.g. a CI service container) without local binaries.
    local_bin = _optional_bin_dir()
    if local_bin is not None:
        os.environ["PATH"] = str(local_bin) + os.pathsep + os.environ.get("PATH", "")
    # psycopg falls back to its pure-Python implementation + this libpq when the
    # binary wheel's DLL cannot load (e.g. under Windows Smart App Control).
    import psycopg  # noqa: PLC0415
    from psycopg import sql  # noqa: PLC0415

    owner_pw = _require(env, "EXAMPILOT_DB_OWNER_PASSWORD")
    app_pw = _require(env, "EXAMPILOT_DB_APP_PASSWORD")
    conninfo = {
        "host": env.get("EXAMPILOT_LOCALDB_HOST", "127.0.0.1"),
        "port": port(env),
        "user": SUPERUSER,
        "password": _require(env, "EXAMPILOT_DB_SUPERUSER_PASSWORD"),
        "connect_timeout": 10,
    }
    with psycopg.connect(dbname="postgres", autocommit=True, **conninfo) as conn:  # pyright: ignore[reportArgumentType]
        for role, password in ((OWNER_ROLE, owner_pw), (APP_ROLE, app_pw)):
            exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone()
            verb = "ALTER" if exists else "CREATE"
            conn.execute(
                sql.SQL(
                    verb + " ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD {}"
                ).format(sql.Identifier(role), sql.Literal(password))
            )
        for database in DATABASES:
            exists = conn.execute(
                "SELECT 1 FROM pg_database WHERE datname = %s", (database,)
            ).fetchone()
            if not exists:
                conn.execute(
                    sql.SQL("CREATE DATABASE {} OWNER {} ENCODING 'UTF8'").format(
                        sql.Identifier(database), sql.Identifier(OWNER_ROLE)
                    )
                )
            conn.execute(
                sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(sql.Identifier(database))
            )
            conn.execute(
                sql.SQL("GRANT CONNECT ON DATABASE {} TO {}, {}").format(
                    sql.Identifier(database), sql.Identifier(OWNER_ROLE), sql.Identifier(APP_ROLE)
                )
            )
    for database in DATABASES:
        with psycopg.connect(dbname=database, autocommit=True, **conninfo) as conn:  # pyright: ignore[reportArgumentType]
            _grant_app_privileges(conn)
    print(f"Provisioned roles {OWNER_ROLE}, {APP_ROLE} and databases {', '.join(DATABASES)}")
    return 0


def _grant_app_privileges(conn: psycopg.Connection[tuple[Any, ...]]) -> None:
    """Runtime role: DML on tables the owner creates; no DDL."""
    from psycopg import sql  # noqa: PLC0415

    owner, app = sql.Identifier(OWNER_ROLE), sql.Identifier(APP_ROLE)
    statements = [
        sql.SQL("ALTER SCHEMA public OWNER TO {}").format(owner),
        sql.SQL("REVOKE CREATE ON SCHEMA public FROM PUBLIC"),
        sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(app),
        sql.SQL(
            "ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA public "
            "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {}"
        ).format(owner, app),
        sql.SQL(
            "ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA public "
            "GRANT USAGE, SELECT ON SEQUENCES TO {}"
        ).format(owner, app),
        # Cover tables that already exist (e.g. re-provisioning after migrations).
        sql.SQL("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {}").format(
            app
        ),
        sql.SQL("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {}").format(app),
    ]
    for statement in statements:
        conn.execute(statement)


COMMANDS = {
    "install-binaries": cmd_install_binaries,
    "init": cmd_init,
    "start": cmd_start,
    "stop": cmd_stop,
    "status": cmd_status,
    "provision": cmd_provision,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("command", choices=[*COMMANDS, "bin-dir"])
    args = parser.parse_args(argv)
    if args.command == "bin-dir":
        print(bin_dir())
        return 0
    return COMMANDS[args.command](read_env_file())


if __name__ == "__main__":
    raise SystemExit(main())
