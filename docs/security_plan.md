# Security plan

Written 2026-12-29, before any real data has been loaded. Real case data from a law firm is confidential, and some of it may be covered by attorney-client confidentiality. The app must protect it before the first real file arrives, not after.

## What we're protecting

- **Real case data:** a firm's cases, even under a made-up firm name. A case type, state, filing date and fee together can identify a real lawsuit, so a fake firm name alone hides little.
- **Secrets:** the database password now; sign-in keys later.
- **Each firm's data from every other user,** once other people can sign in.

## From whom

- Anyone on the same network as the Mac running the app (a café's or office's Wi-Fi).
- Anyone who can read the GitHub repo, which is public.
- Later, other signed-in users, who must see only their own firm's data.

## The steps

| Step | What it does | Status |
|---|---|---|
| 1. Local only, secrets out of Git | Ports on 127.0.0.1 only; the password in an ignored `.env`; `data/private/` for real files; a pre-commit hook and tests that catch slips | Done 2026-12-29 |
| 2. Sign-in and per-firm isolation | Accounts with hashed passwords, expiring signed tokens on every endpoint, and each user seeing only their own firms, with tests that prove one user can't read another's data | Done 2026-12-29 |
| 3. Audit log and deletion | A record of who viewed or changed what, and one command that deletes everything for a firm | Done 2026-12-29 |
| 4. CSV import | Built on steps 1 to 3, with import checks that refuse columns looking like client names or docket numbers | Next |
| 5. Hosting, if shared online | HTTPS, an encrypted managed database, backups, and a written data agreement with each firm | To decide |

## Step 1 in detail

- **Only this Mac can connect.** `docker-compose.yml` publishes Postgres (5432) and the API (8000) on `127.0.0.1`, not on every network interface. The dashboard's dev server (Vite) already listens on localhost only.
- **No password in the code.** The database password lives in `.env` at the repo root, which Git ignores; `.env.example` (committed) shows what goes in it. Docker Compose reads `.env` itself and refuses to start without a password. Commands run on the Mac read it through `api/app/settings.py`, which never falls back to a default password. CI keeps its own throwaway password for a database that exists only during the run.
- **Real files have one home.** `data/private/` is ignored by Git except for its README.
- **Slips are caught twice.** The pre-commit hook (`.githooks/pre-commit`, turned on with `git config core.hooksPath .githooks`) refuses to commit a `.env` file or anything from `data/private/`. `api/tests/test_security_basics.py` fails if a port is published on every interface, if a password appears in tracked code, or if a secret or private file is ever tracked.

## Step 2 in detail

Decided 2026-12-29: accounts the admin creates (no sign-up, no outside sign-in service yet), two roles, and the demo firms readable by everyone.

- **Accounts:** `python -m app.users create <email> [--role admin]` asks for the password twice without showing it. `list`, `disable`, `enable` and `set-password` do the rest. There is no delete: a user's firms would lose their owner, so an account is disabled instead.
- **Passwords** are stored only as scrypt hashes (Python's standard library), each with its own random salt, and must be at least 12 characters. A wrong email takes as long to refuse as a wrong password, and both get the same message, so nobody can find out which emails have accounts.
- **Tokens:** signing in returns a token that lasts 8 hours, signed with `AUTH_SECRET` (in `.env`, no default). It carries a fingerprint of the password hash, so a new password cancels every earlier token, and a disabled account is refused at once. The dashboard keeps the token in the tab's session storage, which is gone when the tab closes, and sends it only to the API.
- **Sign-in limit:** five failed sign-ins for an email within 15 minutes means a wait (429). The count lives in the API's memory, so it resets when the API restarts.
- **Every endpoint** except `/health`, `/auth/login` and the API docs needs a token. A test walks every route and checks that each answers 401 without one.
- **Roles:** an admin sees and changes everything, approves assumption versions and runs the MDL Refresh. An analyst sees their own firms and the demo firms, changes only their own (screening a case saves nothing, so it's allowed on a demo firm), and gets 403 on admin-only actions.
- **Isolation:** each firm records who entered it (`firms.owner_id`; the demo firms have none). Any address with a firm in it is checked before the endpoint runs, and a firm the user may not see answers 404, exactly like one that doesn't exist. Pages that cover several firms (the firm list, the public-data page and report, the model study, the assumption review, the data panel's counts) include only the firms that user may see.

## Step 3 in detail

- **The audit log** (`audit_events`) records every request that names a firm (read or change, allowed or denied), every sign-in (allowed, failed or paused, never the password), and every purge. It keeps who, when, which firm and the method and address, never the data itself. Each entry is written on its own connection and committed at once, so it is kept even when the request fails. Read it with `python -m app.audit [--firm ID] [--user EMAIL]` or, as an admin, `GET /audit`.
- **Deleting a firm's data:** `python -m app.firm_purge <firm id>` shows what would go; with `--yes` it deletes the firm's cases, saved valuations, facility, advance rates and limits, and the firm, in one transaction, and records the purge in the audit log. Demo firms can't be purged.
- **Lockout message:** after five failed sign-ins the API says sign-in is paused for that email for about 15 minutes, and that even the right password is refused until then.
- **Moved to step 4:** the import checks against client names and docket numbers belong with the import itself.

## Changing the password on an existing database

Postgres sets its password only when the database is first created, so a new password in `.env` doesn't change an existing one. The README's update steps run `ALTER USER` once inside the running database to match.

## Not covered (yet)

- **Encryption at rest:** on a Mac, turn on FileVault (System Settings → Privacy & Security). A hosted database would need its own encryption, chosen in step 5.
- **Backups of real data:** none are made. Real data should be a copy of something the firm keeps.
- **The public repo:** it holds synthetic data and public court data only. Real data must never be committed, which is what step 1's checks enforce.

This is engineering practice, not legal advice: before real client data is shared, the firm should say what it requires, in writing.
