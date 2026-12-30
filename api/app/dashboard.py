"""Serve the built dashboard from the API, so one address carries both the page and its data.

In development the dashboard runs on Vite's server (port 5173) and calls the API on port 8000. To share the app
through a tunnel (docs/sharing.md), it's simpler for one address to do both: `npm run build` writes the dashboard to
web/dist, Docker Compose mounts that folder read-only, and this module serves it at /. The API's own addresses are
registered first, so they still win: /firms is the API, / is the dashboard.

Nothing changes when WEB_DIST_DIR is unset or the folder has no index.html (the tests, and development).
The dashboard's files are public, like any web page's; the data behind them still needs a sign-in.
"""
import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles


def dashboard_dir() -> Path | None:
    """The built dashboard's folder, or None if WEB_DIST_DIR is unset or holds no built dashboard."""
    raw = os.environ.get("WEB_DIST_DIR")
    if not raw:
        return None
    path = Path(raw)
    return path if (path / "index.html").is_file() else None


def mount_dashboard(app: FastAPI, path: Path | None = None) -> bool:
    """Serve the dashboard at /, after every route already on `app`. Returns whether it was mounted."""
    path = path or dashboard_dir()
    if path is None:
        return False
    # html=True serves index.html for / ; anything else not found is a 404, never a file outside the folder.
    app.mount("/", StaticFiles(directory=path, html=True), name="dashboard")
    return True
