"""Create a local .env from .env.example with freshly generated passwords.

Refuses to overwrite an existing .env (your secrets are never replaced).

Usage:  python scripts/bootstrap_env.py
"""

from __future__ import annotations

import secrets
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TOKENS = (
    "__SUPERUSER_PASSWORD__",
    "__OWNER_PASSWORD__",
    "__APP_PASSWORD__",
    "__AUTH_TOKEN_SECRET__",
)


def render(template: str) -> str:
    rendered = template
    for token in TOKENS:
        # token_urlsafe output is URL-safe, so it can be embedded in connection URLs.
        rendered = rendered.replace(token, secrets.token_urlsafe(24))
    return rendered


def main() -> int:
    example = REPO_ROOT / ".env.example"
    target = REPO_ROOT / ".env"
    if target.exists():
        print(".env already exists; leaving it unchanged.")
        return 0
    if not example.exists():
        print("error: .env.example not found", file=sys.stderr)
        return 1
    target.write_text(render(example.read_text(encoding="utf-8")), encoding="utf-8")
    print("Created .env with generated local passwords (git-ignored).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
