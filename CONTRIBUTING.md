# Contributing

Thanks for helping. This guide covers how to set up, what every change must
pass, and the rules for educational content.

## Setup

Follow [docs/DEVELOPMENT_SETUP.md](docs/DEVELOPMENT_SETUP.md) (Windows:
[docs/WINDOWS_SETUP.md](docs/WINDOWS_SETUP.md)). Then install the git hooks:

```powershell
.venv\Scripts\python.exe -m pre_commit install
```

## Before you open a pull request

```powershell
powershell -ExecutionPolicy Bypass -File scripts/lint.ps1
powershell -ExecutionPolicy Bypass -File scripts/test.ps1 -Integration -Flutter
```

CI runs the same checks plus builds for Android, Windows and iOS. A change
is ready when CI is green. Do not weaken a test to make it pass; fix the
code or explain in the PR why the test was wrong.

## Code rules

- Python 3.12, formatted with ruff, type-checked with Pyright in strict mode.
- Dart formatted with `dart format` (page width 100), `flutter analyze` clean.
- Database changes always come with an Alembic migration, reviewed by hand
  (autogenerate is a starting point). Never edit a migration that has been
  merged; add a new one.
- Public API changes update [docs/API_REFERENCE.md](docs/API_REFERENCE.md)
  and the Flutter models.
- User-facing strings go in both ARB files (`app_en.arb`, `app_bn.arb`); a
  test checks they match. Bangla text should be reviewed by a native speaker.
- No fake data in the UI: no invented scores, sample results or buttons that
  do nothing. If a feature is not ready, say so on screen.
- AI calls go through `ai_engine`. The mock provider is for tests only.
- No personal data, real recordings or copyrighted exam material in tests
  or fixtures.

## Educational content rules

Read [docs/DATA_LICENSING_POLICY.md](docs/DATA_LICENSING_POLICY.md) first.
In short: public availability is not permission. Never add copyrighted
questions, scrape websites, or bypass logins, paywalls, rate limits or
robots.txt. New sources enter the registry as `discovered` with unknown
rights and wait for review.

## Exam facts

Only add exam format facts (durations, question counts, scoring) with a
citation to the official source and the date you checked it. If you cannot
verify a fact, leave the field empty and mark the record unverified.

## Commits

Use clear, imperative commit messages ("Add exam version filter"). Keep
unrelated changes in separate commits. Never commit `.env`, `.localdb/`,
downloaded content or build output.
