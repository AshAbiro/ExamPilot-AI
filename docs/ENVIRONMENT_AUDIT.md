# Environment audit

Audit date: **2026-12-10**. Reproduce it with the read-only
`powershell -File scripts/doctor.ps1`.

## Machine

| Item | Value |
|---|---|
| OS | Windows 11 Home, build 10.0.26300 |
| Shells | Windows PowerShell 5.1; Git Bash |
| Smart App Control | **On**: blocks unsigned or low-reputation executables and some native Python wheels |
| Free disk on C: | about 2.3 GB (Flutter with the Android SDK needs about 15 GB) |

## Tools

| Tool | Status | Version / note |
|---|---|---|
| Git | OK | 2.54.0.windows.1 |
| uv | OK | 0.11.15 |
| Python (`.venv`) | OK | 3.12.13; created with the standard `venv` module |
| Node.js | OK | 26.2.0 (not used by the project) |
| PostgreSQL | OK | 17.12 (EDB binaries, signed), project-local in `.localdb/`, port 54329, bound to 127.0.0.1, SCRAM auth |
| Flutter / Dart | MISSING as an installation | Verified temporarily with Flutter 3.50.2 and Dart 3.14.2 from a scratch folder (see below) |
| Java (JDK 17) | MISSING | Needed for Android builds |
| Android SDK | MISSING | Needed for Android builds |
| Visual Studio C++ tools | MISSING | Needed for Windows desktop builds |
| Xcode | NOT POSSIBLE | iOS builds need macOS; CI uses a macOS runner |
| Docker | MISSING | Optional; needed only for the compose stack |

## Smart App Control: effects and workarounds

| Problem | Workaround in this repository |
|---|---|
| Console-script launchers (`ruff.exe`, `pytest.exe`, …) are blocked | Every tool runs as `python -m <tool>` from `.venv` |
| SQLAlchemy C extensions are blocked | `UV_NO_BINARY_PACKAGE=sqlalchemy`, `DISABLE_SQLALCHEMY_CEXT=1` |
| psycopg binary wheel is blocked | psycopg uses its pure-Python implementation with the signed `libpq` from `.localdb/pgsql/bin` |
| mypy's compiled wheel is blocked | Pyright (strict) is the type checker |
| pre-commit's remote hook environments are blocked | All hooks are `local` and run from `.venv` |
| Flutter engine tools (`flutter_tester.exe`, `impellerc.exe`, `gen_snapshot.exe`) are unsigned and blocked | **No workaround**: `flutter test`, `run` and `build` cannot execute on this machine |

Turning Smart App Control off is the user's decision and was not done. Check
Microsoft's current guidance on whether it can be turned back on for your
Windows build first. Running Flutter tests and builds in CI avoids the
question. See [WINDOWS_SETUP.md](WINDOWS_SETUP.md).

## How the Flutter code was checked without an installation

To check the Flutter code without installing anything system-wide or
changing security settings:
- the Dart SDK 3.14.2 was downloaded and its SHA-256 checked;
- Flutter 3.50.2 was sparse-cloned into a temporary scratch folder;
- the Flutter tool was run from source.

This was enough for `flutter pub get`, `flutter gen-l10n`, `flutter analyze`
and `dart format`. Anything that needs the engine binaries was blocked.
Nothing was added to `PATH`, and nothing was written outside the scratch
folder and the project.

## Git

The workspace was not inside a Git repository, so one was created with
`git init -b main`. **No commits have been made.** No remote is configured,
and no Git identity was set. Secrets (`.env`), the local database
(`.localdb/`) and generated files are ignored by `.gitignore`.

## Network and services used

- Official sources were opened read-only to check links and record IELTS
  format facts (ielts.org, retrieved 2026-12-10). robots.txt was respected,
  and nothing was scraped or bulk-downloaded.
- No paid API was called. `EXAMPILOT_AI_PROVIDER` is `none`.
