"""Sensitive-data redaction and repository secret hygiene."""

from __future__ import annotations

import logging
import re
import subprocess
from pathlib import Path

import pytest

from app.core.config import REPO_ROOT
from app.core.logging import REDACTED, configure_logging, get_logger, redact_sensitive, redact_text


def test_redacts_sensitive_keys_recursively() -> None:
    event = {
        "event": "connecting",
        "password": "hunter2",
        "database_url": "postgresql://u:p@h/db",
        "nested": {"api_key": "sk-123", "ok": "visible", "items": [{"token": "t"}]},
        "Authorization": "Bearer abc.def",
    }
    out = redact_sensitive(None, "info", event)
    assert out["password"] == REDACTED
    assert out["database_url"] == REDACTED
    assert out["Authorization"] == REDACTED
    assert out["nested"]["api_key"] == REDACTED
    assert out["nested"]["ok"] == "visible"
    assert out["nested"]["items"][0]["token"] == REDACTED


def test_redacts_credentials_inside_free_text() -> None:
    text = "failed to reach postgresql+psycopg://app:s3cr3t@db:5432/x; header Bearer eyJabc.def"
    redacted = redact_text(text)
    assert "s3cr3t" not in redacted
    assert "eyJabc.def" not in redacted
    assert "db:5432/x" in redacted


def test_log_output_contains_no_secrets(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging(level="INFO", json_logs=True)
    get_logger("test").info("db_error", detail="postgresql://app:topsecret@h/db", secret="x")
    logging.getLogger("stdlib").warning("dsn=postgresql://a:pw-in-stdlib@h/db")
    output = capsys.readouterr().out
    assert "topsecret" not in output
    assert "pw-in-stdlib" not in output
    assert '"secret": "[REDACTED]"' in output


def _git(*args: str) -> list[str]:
    try:
        result = subprocess.run(  # noqa: S603
            ["git", *args],  # noqa: S607
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        pytest.skip("git executable not available")
    # `git check-ignore` exits 1 when no path is ignored; anything else is a real failure.
    if result.returncode not in (0, 1) or (result.returncode == 1 and args[0] != "check-ignore"):
        pytest.fail(f"git {args[0]} failed: {result.stderr.strip()}")
    return [line for line in result.stdout.splitlines() if line]


def test_env_file_and_local_data_are_git_ignored() -> None:
    ignored = _git(
        "check-ignore",
        "--no-index",
        ".env",
        ".env.production",
        ".localdb/pgdata/PG_VERSION",
        "data/raw/x.pdf",
        "recordings/a.wav",
        "models/x.safetensors",
    )
    assert len(ignored) == 6
    assert _git("check-ignore", "--no-index", ".env.example", "data/raw/README.md") == []


def test_source_code_is_not_git_ignored() -> None:
    # Regression: an unanchored `models/` pattern once ignored backend/app/models.
    source_files = [
        str(path.relative_to(REPO_ROOT).as_posix())
        for root in ("backend", "ai_engine", "data_pipeline", "scripts", "tests")
        for path in (REPO_ROOT / root).rglob("*.py")
        if "__pycache__" not in path.parts
    ]
    source_files += [
        str(path.relative_to(REPO_ROOT).as_posix())
        for path in (REPO_ROOT / "apps").rglob("*")
        if path.is_file()
        and path.suffix in {".dart", ".arb", ".yaml"}
        and not {".dart_tool", "build", "generated"} & set(path.parts)
    ]
    assert len(source_files) > 50
    assert _git("check-ignore", "--no-index", *source_files) == []


_SECRET_PATTERNS = [
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bsk-(?:proj-|ant-)?[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b"),
    re.compile(r"\bghp_[A-Za-z0-9]{36}\b"),
    # credentials in a URL, unless clearly a placeholder/test value
    re.compile(
        r"postgres(?:ql)?(?:\+psycopg)?://[^:\s/@]+:(?!__|\$\{|CHANGE|change|secret-pw|x@|y@|p@|pw@|"
        r"s3cr3t|topsecret|pw-in|Str0ng|postgres@|ci-|\{)[^@\s]{6,}@"
    ),
]


def test_no_secrets_in_files_that_would_be_committed() -> None:
    files = _git("ls-files", "--cached", "--others", "--exclude-standard")
    offenders: list[str] = []
    for name in files:
        path = Path(REPO_ROOT, name)
        if path.suffix in {".png", ".jpg", ".ico", ".zip", ".pdf"} or not path.is_file():
            continue
        try:
            content = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        offenders += [f"{name}: {p.pattern[:30]}" for p in _SECRET_PATTERNS if p.search(content)]
    assert offenders == []
