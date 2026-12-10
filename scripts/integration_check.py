"""Full-stack integration check (backend side).

Steps: verify PostgreSQL -> apply migrations -> seed development metadata ->
start the real API (uvicorn) on a free port -> wait for /ready -> run
tests/integration over HTTP -> stop the API. Exit code is non-zero on any failure.

Requires a running database configured in .env (see scripts/localdb.py or
docker compose). Run from the repository root:

    python scripts/integration_check.py
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx

REPO_ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable


def step(title: str, args: list[str], env: dict[str, str]) -> None:
    print(f"\n==> {title}", flush=True)
    result = subprocess.run(args, cwd=REPO_ROOT, env=env, check=False)  # noqa: S603
    if result.returncode != 0:
        raise SystemExit(f"FAILED: {title} (exit {result.returncode})")


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def wait_ready(url: str, timeout: float = 60) -> None:
    deadline = time.monotonic() + timeout
    last = "no response"
    while time.monotonic() < deadline:
        try:
            response = httpx.get(f"{url}/ready", timeout=3)
            if response.status_code == 200:
                return
            last = f"HTTP {response.status_code}: {response.text[:200]}"
        except httpx.HTTPError as exc:
            last = type(exc).__name__
        time.sleep(1)
    raise SystemExit(f"API did not become ready within {timeout}s ({last})")


def main() -> int:
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(filter(None, ["backend", env.get("PYTHONPATH")]))
    step("database connectivity", [PY, "-m", "app.cli", "check-db"], env)
    step(
        "apply migrations",
        [PY, "-m", "alembic", "-c", "backend/alembic.ini", "upgrade", "head"],
        env,
    )
    step("seed development metadata", [PY, "-m", "app.cli", "seed-dev"], env)

    port = free_port()
    url = f"http://127.0.0.1:{port}"
    print(f"\n==> start API on {url}", flush=True)
    server = subprocess.Popen(  # noqa: S603
        [
            PY,
            "-m",
            "uvicorn",
            "app.main:create_app",
            "--factory",
            "--app-dir",
            "backend",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        cwd=REPO_ROOT,
        env=env,
    )
    try:
        wait_ready(url)
        print("API ready", flush=True)
        step(
            "integration tests over HTTP",
            [PY, "-m", "pytest", "tests/integration", "-q", "-p", "no:cacheprovider"],
            {**env, "EXAMPILOT_LIVE_API_URL": url},
        )
    finally:
        server.terminate()
        try:
            server.wait(timeout=15)
        except subprocess.TimeoutExpired:
            server.kill()
        print("API stopped", flush=True)
    print("\nINTEGRATION CHECK PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
