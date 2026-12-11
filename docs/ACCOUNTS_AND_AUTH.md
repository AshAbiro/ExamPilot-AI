# Learner accounts and authentication (Phase 1.9, backend)

Learners register with an e-mail address and password. Administrative work
still uses the separate admin API tokens (`docs/RESOURCE_SECURITY.md`); a
learner account has no administrative rights.

## Endpoints (`/api/v1`)

| Method and path | Purpose | Auth |
|---|---|---|
| `POST /auth/register` | Create an account; returns tokens (201) | rate-limited |
| `POST /auth/login` | Sign in; returns tokens | rate-limited |
| `POST /auth/refresh` | Exchange a refresh token for new tokens (rotation) | rate-limited |
| `POST /auth/logout` | End this session | bearer |
| `POST /auth/logout-all` | End every session of the account | bearer |
| `GET /me` | Account and learning profile | bearer |
| `PATCH /me/profile` | Update onboarding preferences (partial; `null` clears) | bearer |
| `POST /me/password` | Change password; signs out other sessions | bearer |
| `GET /me/export` | Everything stored about the account (JSON) | bearer |
| `DELETE /me` | Delete the account permanently (`password` and `confirm: true`) | bearer |

`/me` routes never take a user id, so one learner cannot address another
learner's data.

## Security design

- **Passwords:** scrypt (N=2^15, r=8, p=1, 16-byte salt), compared in
  constant time. Minimum 10 characters, no leading/trailing spaces, must not
  contain the e-mail name.
- **Sign-in errors:** a wrong password and an unknown e-mail get the same
  message. Unknown e-mails still run a dummy hash, so timing doesn't reveal
  which accounts exist.
- **Lockout:** after `EXAMPILOT_AUTH_MAX_FAILED_LOGINS` (default 5) wrong
  passwords, the account refuses sign-in for `EXAMPILOT_AUTH_LOCKOUT_MINUTES`
  (default 15).
- **Rate limit:** `EXAMPILOT_AUTH_RATE_LIMIT_PER_MINUTE` attempts (default 10)
  per client address on register, login and refresh. This limit is per
  process; the lockout is the process-independent defence.
- **Access tokens:**
  - HMAC-SHA256 signed and short-lived (`EXAMPILOT_AUTH_ACCESS_TOKEN_MINUTES`,
    default 15).
  - Each request also checks the session in the database, so sign-out,
    password change, deletion and disabling take effect immediately.
  - Production refuses to start without `EXAMPILOT_AUTH_TOKEN_SECRET`
    (at least 32 characters). Outside production a random per-process key is
    used, so tokens stop working after a restart.
- **Refresh tokens:**
  - Random 256-bit, stored only as SHA-256, valid for
    `EXAMPILOT_AUTH_REFRESH_TOKEN_DAYS` (default 30), rotated on every use.
  - Presenting an already-used refresh token revokes all of the account's
    sessions, because it means the token was copied.
- **Deletion:** removes the user row, which cascades to sessions, profile
  and exam attempts in the database. The export lists the account, profile,
  session metadata and attempts (answers and scores); it contains no
  password hash or tokens.

## App

Settings has an Account section. Signed-out learners are sent to the
sign-in screen. Signed-in learners open the Account screen, which offers:

- **Study goals.** Target exam, exam date, target band (labelled as the
  learner's own goal), current level and daily study time, saved with
  `PATCH /me/profile`. The exam date feeds the "days until your exam" line
  in the study plan.
- **Password change.** This signs out the learner's other devices.
- **Copy my data.** Copies the full export (`GET /me/export`) to the
  clipboard as JSON.
- **Sign out on all devices.** Ends every session, using
  `POST /auth/logout-all`.
- **Delete account.** Needs the password and a confirmation, and cannot be
  undone.

Notification preferences are stored by the API but not shown, because no
reminders are sent yet.

Code: `apps/student_app/lib/features/account/*`.

## Not available yet

- **Password reset by e-mail:** no e-mail service is configured. Until one
  is authorised, a forgotten password cannot be recovered by the learner,
  and the app must not show a reset option that doesn't work.
- **E-mail verification:** needs the same e-mail service.
- **Staying signed in across app restarts:** the app has sign-in and
  registration screens, but keeps tokens in memory only, so learners sign in
  again after restarting it. Persisting the refresh token needs platform
  secure storage (Keychain or Keystore), which is not added yet.
- **Reminder notifications:** no notification service, so the reminder
  preferences have no effect yet and are not shown in the app.
