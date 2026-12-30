"""Settings from the environment, with the repo's .env file as a fallback (docs/security_plan.md).

The database password lives in .env at the repo root, which Git ignores; .env.example shows what goes
in it. Nothing in the code holds a password.

- Docker Compose reads .env itself and hands the API container a full DATABASE_URL.
- Commands run on your Mac (pytest, python -m app.seed, ...) call load_env_file(), which copies .env
  into the environment without overwriting anything already set there, and database_url() builds the
  URL from the POSTGRES_* values.
- CI sets DATABASE_URL directly for its throwaway database, and has no .env.
"""
from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import quote

REPO = Path(__file__).resolve().parents[2]
ENV_FILE = REPO / ".env"


def read_env_file(path: Path) -> dict[str, str]:
    """KEY=VALUE lines. Blank lines and # comments are skipped; "export " and surrounding quotes are removed."""
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.removeprefix("export ").strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        elif " #" in value:  # a comment after an unquoted value
            value = value.split(" #", 1)[0].rstrip()
        if key:
            values[key] = value
    return values


def load_env_file(path: Path = ENV_FILE) -> list[str]:
    """Copy the file's values into os.environ, never overwriting one already set. Returns the keys it set."""
    loaded = []
    for key, value in read_env_file(path).items():
        if key not in os.environ:
            os.environ[key] = value
            loaded.append(key)
    return loaded


class MissingSecret(RuntimeError):
    """No database password anywhere: the app won't fall back to a default one."""


def auth_secret() -> str:
    """The key that signs sign-in tokens (AUTH_SECRET). No default: a known key would let anyone make tokens."""
    secret = os.getenv("AUTH_SECRET")
    if not secret:
        raise MissingSecret("No AUTH_SECRET. Add one to .env in the repo root (see .env.example and "
                            "docs/security_plan.md).")
    return secret


def database_url() -> str:
    """DATABASE_URL if set; otherwise built from POSTGRES_USER, POSTGRES_PASSWORD, POSTGRES_DB,
    POSTGRES_HOST and POSTGRES_PORT. There is no default password."""
    if url := os.getenv("DATABASE_URL"):
        return url
    password = os.getenv("POSTGRES_PASSWORD")
    if not password:
        raise MissingSecret("No database password. Copy .env.example to .env in the repo root and set "
                            "POSTGRES_PASSWORD (see docs/security_plan.md).")
    user = quote(os.getenv("POSTGRES_USER", "monitor"), safe="")  # quote: an @ or / in a password is escaped
    host = os.getenv("POSTGRES_HOST", "localhost")
    port = int(os.getenv("POSTGRES_PORT", "5432"))
    name = quote(os.getenv("POSTGRES_DB", "monitor"), safe="")
    return f"postgresql+psycopg://{user}:{quote(password, safe='')}@{host}:{port}/{name}"
