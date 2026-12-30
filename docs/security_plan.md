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
| 2. Sign-in and per-firm isolation | Accounts with hashed passwords, expiring signed tokens on every endpoint, and each user seeing only their own firms, with tests that prove one user can't read another's data | Next |
| 3. Audit log, import checks, deletion | A record of who viewed or changed what; the import refuses columns that look like client names or docket numbers; one command deletes everything for a firm | Planned |
| 4. CSV import | Built on steps 1 to 3 | Planned |
| 5. Hosting, if shared online | HTTPS, an encrypted managed database, backups, and a written data agreement with each firm | To decide |

## Step 1 in detail

- **Only this Mac can connect.** `docker-compose.yml` publishes Postgres (5432) and the API (8000) on `127.0.0.1`, not on every network interface. The dashboard's dev server (Vite) already listens on localhost only.
- **No password in the code.** The database password lives in `.env` at the repo root, which Git ignores; `.env.example` (committed) shows what goes in it. Docker Compose reads `.env` itself and refuses to start without a password. Commands run on the Mac read it through `api/app/settings.py`, which never falls back to a default password. CI keeps its own throwaway password for a database that exists only during the run.
- **Real files have one home.** `data/private/` is ignored by Git except for its README.
- **Slips are caught twice.** The pre-commit hook (`.githooks/pre-commit`, turned on with `git config core.hooksPath .githooks`) refuses to commit a `.env` file or anything from `data/private/`. `api/tests/test_security_basics.py` fails if a port is published on every interface, if a password appears in tracked code, or if a secret or private file is ever tracked.

## Changing the password on an existing database

Postgres sets its password only when the database is first created, so a new password in `.env` doesn't change an existing one. The README's update steps run `ALTER USER` once inside the running database to match.

## Not covered (yet)

- **Encryption at rest:** on a Mac, turn on FileVault (System Settings → Privacy & Security). A hosted database would need its own encryption, chosen in step 5.
- **Backups of real data:** none are made. Real data should be a copy of something the firm keeps.
- **The public repo:** it holds synthetic data and public court data only. Real data must never be committed, which is what step 1's checks enforce.

This is engineering practice, not legal advice: before real client data is shared, the firm should say what it requires, in writing.
