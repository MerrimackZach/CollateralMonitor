"""Security step 1 (docs/security_plan.md): local-only ports, no passwords in the code, real data kept out of Git.

These read the repo's own files, so a slip (a published port, a password in the code, a tracked .env or a
private file) fails the tests before it is pushed.
"""
import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from app import settings

REPO = Path(__file__).resolve().parents[2]
HAS_GIT = shutil.which("git") is not None and (REPO / ".git").exists()
needs_git = pytest.mark.skipif(not HAS_GIT, reason="needs git and a clone of the repo")


def tracked() -> list[str]:
    return subprocess.run(["git", "ls-files"], cwd=REPO, capture_output=True, text=True, check=True).stdout.split()


def compose() -> dict:
    return yaml.safe_load((REPO / "docker-compose.yml").read_text())


def test_every_port_is_this_machine_only():
    for name, service in compose()["services"].items():
        for port in service.get("ports", []):
            assert str(port).startswith("127.0.0.1:"), f"{name} publishes {port} on every network interface"


def test_compose_takes_the_password_from_env():
    services = compose()["services"]
    assert services["db"]["environment"]["POSTGRES_PASSWORD"].startswith("${POSTGRES_PASSWORD:?")
    assert "${POSTGRES_PASSWORD:?" in services["api"]["environment"]["DATABASE_URL"]
    assert services["api"]["environment"]["AUTH_SECRET"].startswith("${AUTH_SECRET:?")  # no default signing key


@needs_git
def test_no_password_in_tracked_code():
    """The old default user:password pair is allowed only for CI's throwaway database."""
    old_default = "monitor" + ":" + "monitor"  # built in two pieces so this file doesn't contain it
    allowed = {".github/workflows/ci.yml"}
    for path in tracked():
        if path in allowed or not path.endswith((".py", ".ts", ".tsx", ".yml", ".yaml", ".ini", ".toml", ".json")):
            continue
        assert old_default not in (REPO / path).read_text(errors="ignore"), path


@needs_git
def test_no_secrets_or_private_data_tracked():
    for path in tracked():
        name = Path(path).name
        assert not (name == ".env" or (name.startswith(".env.") and name != ".env.example")), path
        assert not path.startswith("data/private/") or path == "data/private/README.md", path
        assert not path.startswith("validation/raw/"), path  # downloaded court data holds party names


@needs_git
def test_gitignore_covers_them():
    for path in (".env", ".env.local", "data/private/cases.csv"):
        assert subprocess.run(["git", "check-ignore", "-q", path], cwd=REPO).returncode == 0, path
    for path in (".env.example", "data/private/README.md"):
        assert subprocess.run(["git", "check-ignore", "-q", path], cwd=REPO).returncode == 1, path


def test_example_env_holds_no_real_password():
    values = settings.read_env_file(REPO / ".env.example")
    assert values == {"POSTGRES_USER": "monitor", "POSTGRES_PASSWORD": "change-me", "POSTGRES_DB": "monitor",
                      "AUTH_SECRET": "change-me-too"}


@pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
def test_pre_commit_hook_refuses_secrets_and_private_files(tmp_path):
    """Run the real hook in a throwaway repo."""
    def git(*args, check=True):
        return subprocess.run(["git", *args], cwd=tmp_path, capture_output=True, text=True, check=check)

    git("init", "-q")
    hook = REPO / ".githooks" / "pre-commit"
    assert os.access(hook, os.X_OK), "the hook must be executable: chmod +x .githooks/pre-commit"

    def staged_ok(*files) -> bool:
        git("reset", "-q")
        for f in files:
            (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / f).write_text("x")
            git("add", "-f", f)
        return subprocess.run([str(hook)], cwd=tmp_path, capture_output=True).returncode == 0

    assert staged_ok("api/app/x.py", ".env.example", "data/private/README.md")
    assert not staged_ok(".env")
    assert not staged_ok("api/.env.local")
    assert not staged_ok("data/private/cases.csv")


# ---------- app/settings.py ----------

def test_reads_an_env_file(tmp_path):
    f = tmp_path / ".env"
    f.write_text('# a comment\n\nexport A=1\nB = "two words"\nC=\'x\'\nD=plain # trailing\nnot a line\n')
    assert settings.read_env_file(f) == {"A": "1", "B": "two words", "C": "x", "D": "plain"}
    assert settings.read_env_file(tmp_path / "missing") == {}


def test_load_never_overwrites(tmp_path, monkeypatch):
    f = tmp_path / ".env"
    f.write_text("SEC_TEST_A=from-file\nSEC_TEST_B=from-file\n")
    monkeypatch.setenv("SEC_TEST_A", "already-set")
    monkeypatch.delenv("SEC_TEST_B", raising=False)
    assert settings.load_env_file(f) == ["SEC_TEST_B"]
    assert os.environ["SEC_TEST_A"] == "already-set" and os.environ["SEC_TEST_B"] == "from-file"
    monkeypatch.delenv("SEC_TEST_B")


def test_auth_secret(monkeypatch):
    monkeypatch.delenv("AUTH_SECRET", raising=False)
    with pytest.raises(settings.MissingSecret):
        settings.auth_secret()  # no default key, ever
    monkeypatch.setenv("AUTH_SECRET", "k")
    assert settings.auth_secret() == "k"


def test_database_url(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    for key in ("POSTGRES_USER", "POSTGRES_DB", "POSTGRES_HOST", "POSTGRES_PORT"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.delenv("POSTGRES_PASSWORD", raising=False)
    with pytest.raises(settings.MissingSecret):
        settings.database_url()  # no default password, ever
    monkeypatch.setenv("POSTGRES_PASSWORD", "p@ss/word")
    assert settings.database_url() == "postgresql+psycopg://monitor:p%40ss%2Fword@localhost:5432/monitor"
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@h:1/d")
    assert settings.database_url() == "postgresql+psycopg://u:p@h:1/d"  # an explicit URL wins
