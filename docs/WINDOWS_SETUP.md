# Windows setup

Tested on Windows 11 Home (build 26300) with Windows PowerShell 5.1.

## 1. Install the basics

- Git for Windows
- uv: `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`
  (or `winget install astral-sh.uv`)

Check with:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/doctor.ps1
```

`doctor.ps1` only reports; it never installs or changes anything.

## 2. Backend in one command

```powershell
powershell -ExecutionPolicy Bypass -File scripts/setup.ps1
```

This creates `.venv` (Python 3.12), installs locked dependencies, writes
`.env` with random passwords, downloads EnterpriseDB's signed PostgreSQL 17
portable binaries (about 390 MB, SHA-256 pinned) into `.localdb/`, creates
a local cluster listening only on 127.0.0.1:54329, provisions roles and
databases, applies migrations and loads the development seed. It is safe to
run again; nothing is deleted.

Daily use:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/start.ps1    # PostgreSQL + migrations + API (Ctrl+C stops the API)
powershell -ExecutionPolicy Bypass -File scripts/stop.ps1     # stops PostgreSQL (data kept)
powershell -ExecutionPolicy Bypass -File scripts/test.ps1 -Integration
powershell -ExecutionPolicy Bypass -File scripts/lint.ps1
```

`start.ps1 -Lan` binds the API to all interfaces so a phone on the same
Wi-Fi can reach it (allow it through the firewall; trusted networks only).

## Smart App Control

If Windows **Smart App Control** is on (the doctor prints its state), it
blocks unsigned executables and DLLs. On the development machine it
blocked:

| Blocked | Workaround used by the scripts |
|---|---|
| uv's virtual-environment launcher | `.venv` is created with Python's own `venv` module |
| Console-script launchers (`ruff.exe`, `pytest.exe`, …) | Tools run as `python -m <tool>` |
| SQLAlchemy's compiled extensions | Built from source without C extensions (`UV_NO_BINARY_PACKAGE=sqlalchemy`, `DISABLE_SQLALCHEMY_CEXT=1`) |
| psycopg's binary wheel DLL | psycopg falls back to its pure-Python mode using the signed `libpq.dll` from `.localdb\pgsql\bin` (added to PATH by the scripts and VS Code launch configs) |
| mypy's compiled build | Pyright is used instead |
| pre-commit's own hook environments | Hooks run from `.venv` (`language: system`) |
| Unsigned PostgreSQL builds (e.g. some pip-packaged servers) | Signed EnterpriseDB binaries are used |
| Flutter engine tools (`flutter_tester.exe`, `impellerc.exe`, …) | No workaround: Flutter tests and builds run in CI (see section 3) |

All of this except Flutter is automatic in the scripts. Performance is slightly lower in
pure-Python mode but fine for development. You do **not** need to turn
Smart App Control off.

## 3. Flutter (student app)

Needs about 15 GB free in total for Flutter, the Android SDK and Visual
Studio.

1. Install Flutter stable (https://docs.flutter.dev/get-started/install/windows),
   add `flutter\bin` to PATH, run `flutter doctor`.
2. For Windows desktop builds: Visual Studio 2022 or later with
   "Desktop development with C++".
3. For Android: see [ANDROID_SETUP.md](ANDROID_SETUP.md).
4. Generate the platform folders and run:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/setup.ps1 -SkipDatabase -Flutter
cd apps\student_app
flutter run -d windows
```

**Smart App Control and Flutter (verified on the development machine,
2026-12-10, Flutter 3.50.2):** the Dart VM (`dart.exe`) is allowed, so
`flutter pub get`, `flutter gen-l10n`, `flutter analyze` and `dart format`
work. The engine's Windows binaries (`flutter_tester.exe`, `impellerc.exe`,
`gen_snapshot.exe`, `font-subset.exe`) are **not code-signed and are
blocked**, so `flutter test`, `flutter run` and `flutter build` fail with
"An Application Control policy has blocked this file". On such a machine,
rely on CI for Flutter tests and builds, or use a machine where Smart App
Control is off.

## 4. Docker (optional)

Docker Desktop with the WSL 2 backend. Then follow the Docker section of
[DEPLOYMENT_STRATEGY.md](DEPLOYMENT_STRATEGY.md). Not tested on the
development machine (Docker is not installed there).

## Troubleshooting

| Symptom | Fix |
|---|---|
| `An Application Control policy has blocked this file` | Smart App Control; use the scripts (see above) |
| `password authentication failed` | `.env` passwords differ from the cluster's; run `scripts/localdb.py provision` to re-apply them |
| `/ready` says migrations expected X | `python -m alembic -c backend/alembic.ini upgrade head` |
| Port 54329 in use | Set `EXAMPILOT_LOCALDB_PORT` in `.env` and update the three database URLs |
