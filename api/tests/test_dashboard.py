"""The API can serve the built dashboard (app/dashboard.py) without hiding any API address."""
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.dashboard import dashboard_dir, mount_dashboard


def built(tmp_path):
    (tmp_path / "index.html").write_text("<!doctype html><title>dashboard</title>")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("console.log('hi')")
    return tmp_path


def small_app():
    app = FastAPI()

    @app.get("/firms")
    def firms():
        return [{"id": 1}]

    return app


def test_no_folder_means_no_dashboard(monkeypatch, tmp_path):
    monkeypatch.delenv("WEB_DIST_DIR", raising=False)
    assert dashboard_dir() is None
    monkeypatch.setenv("WEB_DIST_DIR", str(tmp_path))  # a folder, but nothing built in it
    assert dashboard_dir() is None


def test_built_folder_is_found(monkeypatch, tmp_path):
    monkeypatch.setenv("WEB_DIST_DIR", str(built(tmp_path)))
    assert dashboard_dir() == tmp_path


def test_dashboard_served_and_api_still_wins(tmp_path):
    app = small_app()
    assert mount_dashboard(app, built(tmp_path))
    client = TestClient(app)
    page = client.get("/")
    assert page.status_code == 200 and "dashboard" in page.text
    assert client.get("/assets/app.js").status_code == 200
    assert client.get("/firms").json() == [{"id": 1}]  # the API route, not a file
    assert client.get("/nothing-here.js").status_code == 404


def test_no_files_outside_the_folder(tmp_path):
    (tmp_path / "secret.txt").write_text("keep out")
    dist = tmp_path / "dist"
    dist.mkdir()
    app = small_app()
    mount_dashboard(app, built(dist))
    client = TestClient(app)
    assert client.get("/../secret.txt").status_code == 404
    assert client.get("/%2e%2e/secret.txt").status_code == 404


def test_real_app_unchanged_without_a_build(anonymous):
    # The test settings set no WEB_DIST_DIR, so / is not served and the API answers as before.
    assert anonymous.get("/").status_code == 404
    assert anonymous.get("/health").json() == {"status": "ok"}
