"""The data pipeline behind the MDL tracker: real refresh of JPML reports, and the
sources panel (MDL tracker step 5).

Refresh, in four steps the page shows as a progress bar:
1. read the JPML's two report pages and collect every "Pending MDL Dockets By
   Actions Pending" PDF dated after the newest report we have;
2. download those PDFs;
3. read each with validation/jpml_parse.py and check it against its own summary
   lines (a report that fails the check stops the refresh, and nothing is written);
4. add the rows to the counts and recompute momentum with validation/mdl_momentum.py
   (the rules in docs/mdl_tracker_plan.md).

Everything a refresh writes goes in LIVE_DIR (validation/live, ignored by Git), never
over the committed results, so the documented numbers always reproduce. The tracker
reads LIVE_DIR's files when they exist. The refresh adds new reports to the existing
counts instead of re-reading every PDF, so it works where the old PDFs aren't stored.
"""

from __future__ import annotations

import csv
import json
import os
import re
import sys
import threading
import urllib.request
from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd

import app.public_data_pdf as public_data_pdf

VALIDATION_DIR = Path(os.getenv("VALIDATION_DIR") or Path(__file__).resolve().parents[2] / "validation")
LIVE_DIR = Path(os.getenv("LIVE_DATA_DIR") or VALIDATION_DIR / "live")
PAGES = [  # the current reports, and the archive of earlier ones
    "https://www.jpml.uscourts.gov/pending-mdls-0",
    "https://www.jpml.uscourts.gov/pending-mdl-reports-archive",
]
USER_AGENT = "CollateralMonitor/1.0 (portfolio project; github.com/MerrimackZach/CollateralMonitor)"
TIMEOUT = 30  # seconds per request
LINK = re.compile(
    r"""href=["'](?P<url>[^"']*Pending_MDL_Dockets_By_Actions_Pending-(?P<month>[A-Za-z]+)-(?P<day>\d{1,2})-(?P<year>\d{4})(?:_\d+)?\.pdf)["']""",
    re.IGNORECASE,
)
MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}
STEPS = 4
READ_LINES = None  # tests swap in a stand-in for the PDF reader

# Freshness by how often each source is published: (fresh under, aging under) in days.
CADENCE = {"monthly": (45, 90), "quarterly": (120, 240), "yearly": (450, 600)}
IDB_THROUGH = date(2026, 9, 30)  # the federal case file is followed to this date (validation plan)
TABLES_THROUGH = date(2025, 9, 30)  # uscourts.gov tables C-4, C-5, C-12 for fiscal 2025

_lock = threading.Lock()
_state: dict = {"status": "idle", "step": 0, "progress": 0.0, "message": "", "new_reports": [], "error": None,
                "changes": []}


# ---------- files ----------

def live_dir() -> Path:
    return Path(LIVE_DIR)


def momentum_path() -> Path:
    """The momentum rows the tracker shows now: the live copy once a refresh has written one."""
    live = live_dir() / "mdl_momentum.csv"
    return live if live.exists() else Path(public_data_pdf.OUTPUT) / "mdl_momentum.csv"


def counts_path() -> Path:
    """The counts the tracker uses: the live copy once a refresh has written one."""
    live = live_dir() / "jpml_mdl_counts.csv"
    return live if live.exists() else Path(public_data_pdf.OUTPUT) / "jpml_mdl_counts.csv"


def _validation_modules():
    """validation/jpml_parse.py and mdl_momentum.py (mounted read-only in Docker)."""
    if str(VALIDATION_DIR) not in sys.path:
        sys.path.append(str(VALIDATION_DIR))
    import jpml_parse
    import mdl_momentum

    return jpml_parse, mdl_momentum


def read_saved() -> dict:
    path = live_dir() / "state.json"
    return json.loads(path.read_text()) if path.exists() else {}


def _save(**fields) -> None:
    live_dir().mkdir(parents=True, exist_ok=True)
    saved = {**read_saved(), **fields}
    (live_dir() / "state.json").write_text(json.dumps(saved, indent=2))


def label_changes(before: pd.DataFrame, after: pd.DataFrame) -> list[dict]:
    """Every tracked MDL whose trend label or stage lane is different after a refresh,
    including MDLs that only now reached the tracker (their "before" is None).
    tracker_name is imported inside: mdl_tracker_routes imports this module."""
    from app.mdl_tracker_routes import tracker_name

    old = before.set_index(before["mdl"].astype(str)) if len(before) else pd.DataFrame(columns=["label", "lane"])
    changes = []
    for row in after.itertuples(index=False):
        mdl = str(row.mdl)
        was = old.loc[mdl] if mdl in old.index else None
        label_from = None if was is None else was["label"]
        lane_from = None if was is None else was["lane"]
        if label_from != row.label or lane_from != row.lane:
            changes.append({"mdl": mdl, "name": tracker_name(row.litigation), "label_from": label_from,
                            "label_to": row.label, "lane_from": lane_from, "lane_to": row.lane})
    return changes


def _finish(status: str, message: str, new_reports: list[str], changes: list[dict], error: str | None = None,
            checked: str | None = None, latest: str | None = None) -> None:
    """Record the end of a run, in memory (for polling) and in state.json (for the next visit)."""
    finished = datetime.now(UTC).isoformat(timespec="seconds")
    with _lock:
        _state.update(status=status, message=message, new_reports=new_reports, changes=changes, error=error,
                      **({"step": STEPS, "progress": 1.0} if status == "done" else {}))
    saved = {"last_run": {"status": status, "finished_at": finished, "message": message,
                          "new_reports": new_reports, "changes": changes}}
    if checked:  # only a successful check moves "last checked"
        saved |= {"checked_at": checked, "latest_report": latest}
    _save(**saved)


# ---------- step 1: find reports ----------

def find_reports(html: str) -> dict[date, str]:
    """Report date -> PDF address, for every Actions Pending report linked from a page."""
    found = {}
    for m in LINK.finditer(html):
        month = MONTHS.get(m["month"][:3].lower())
        if month is None:
            continue
        url = m["url"] if m["url"].startswith("http") else "https://www.jpml.uscourts.gov" + m["url"]
        found[date(int(m["year"]), month, int(m["day"]))] = url
    return found


def fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        return response.read()


def latest_known(counts: pd.DataFrame) -> date:
    return pd.to_datetime(counts["report_date"]).max().date()


# ---------- the refresh ----------

def _progress(step: int, message: str) -> None:
    with _lock:
        _state.update(step=step, progress=step / STEPS, message=message)


def run_refresh(get=None, read_lines=None) -> dict:
    """Run the four steps; returns the final state. get and read_lines are swapped in tests."""
    jp, mm = _validation_modules()
    get = get or fetch  # looked up now, so a test can replace pipeline.fetch
    read_lines = read_lines or READ_LINES or jp.read_pdf_lines
    with _lock:
        _state.update(status="running", step=0, progress=0.0, message="Starting", new_reports=[], error=None,
                      changes=[])
    try:
        counts = pd.read_csv(counts_path(), dtype={"mdl": str})
        latest = latest_known(counts)

        _progress(0, f"Checking jpml.uscourts.gov for reports after {latest:%b %-d, %Y}")
        links: dict[date, str] = {}
        for page in PAGES:
            links.update(find_reports(get(page).decode("utf-8", "replace")))
        new = sorted(d for d in links if d > latest)
        checked = datetime.now(UTC).isoformat(timespec="seconds")
        if not new:
            _finish("done", f"No new report since {latest:%b %-d, %Y}", [], [], checked=checked,
                    latest=latest.isoformat())
            return dict(_state)

        _progress(1, f"Downloading {len(new)} new report{'s' if len(new) > 1 else ''}")
        raw = live_dir() / "raw"
        raw.mkdir(parents=True, exist_ok=True)
        files = []
        for d in new:
            path = raw / f"jpml_{d.isoformat()}.pdf"
            path.write_bytes(get(links[d]))
            files.append(path)

        _progress(2, "Reading and checking pending counts")
        names = dict(zip(counts["mdl"].astype(str), counts["litigation"]))
        rows = []
        for path in files:
            report = jp.parse_lines(read_lines(path), names)
            problems = jp.check(report)
            if problems:  # the report disagrees with its own summary lines: write nothing
                raise ValueError(f"{report.report_date}: " + "; ".join(problems))
            rows += [{"report_date": report.report_date.isoformat(), **r} for r in report.rows]

        _progress(3, "Recomputing labels and lanes")
        added = pd.DataFrame(rows, columns=["report_date", "mdl", "litigation", "pending", "total"])
        merged = pd.concat([counts[~counts["report_date"].isin(added["report_date"])], added], ignore_index=True)
        merged = merged.sort_values(["report_date", "mdl"], key=lambda s: s if s.name == "report_date"
                                    else s.astype(int), ignore_index=True)
        before = pd.read_csv(momentum_path(), dtype={"mdl": str}) if momentum_path().exists() else pd.DataFrame()
        live_dir().mkdir(parents=True, exist_ok=True)
        merged.to_csv(live_dir() / "jpml_mdl_counts.csv", index=False)
        table, series = mm.momentum(mm.load_counts(live_dir() / "jpml_mdl_counts.csv"), mm.portfolio_mdls())
        changes = label_changes(before, table)
        table.to_csv(live_dir() / "mdl_momentum.csv", index=False)
        series.to_csv(live_dir() / "mdl_momentum_series.csv", index=False)

        newest = new[-1]
        _finish("done", f"Added {len(new)} report{'s' if len(new) > 1 else ''}, newest {newest:%b %-d, %Y}",
                [d.isoformat() for d in new], changes, checked=checked, latest=newest.isoformat())
    except Exception as err:  # network, parsing or check failure: report it, keep the old data
        _finish("error", f"Refresh failed: {err}", [], [], error=str(err))
    return dict(_state)


def start_refresh(background: bool = True) -> dict:
    """Start a refresh unless one is running; returns the state right away."""
    with _lock:
        if _state["status"] == "running":
            return dict(_state)
        _state.update(status="running", step=0, progress=0.0, message="Starting", error=None)
    if background:
        threading.Thread(target=run_refresh, daemon=True).start()
        with _lock:
            return dict(_state)
    return run_refresh()


def refresh_state() -> dict:
    """The live state (for polling) plus what state.json remembers: last check, newest report, last run."""
    saved = read_saved()
    with _lock:
        return {**_state, **{k: saved.get(k) for k in ("checked_at", "latest_report", "last_run")}}


# ---------- the sources panel ----------

def freshness(as_of: date | None, cadence: str | None, today: date) -> tuple[float, str]:
    """(ring fill 0 to 1, status) for a source published on a cadence; reference data is always full."""
    if cadence is None or as_of is None:
        return 1.0, "reference"
    fresh, aging = CADENCE[cadence]
    age = (today - as_of).days
    status = "fresh" if age < fresh else "aging" if age < aging else "stale"
    return round(max(0.05, min(1.0, 1 - age / (aging * 1.25))), 3), status


def _rows(path: Path) -> int:
    if not path.exists():
        return 0
    with path.open(newline="") as fh:
        return sum(1 for _ in csv.DictReader(fh))


def sources(case_count: int, firm_count: int, public_case_count: int, today: date | None = None) -> list[dict]:
    """The five sources the panel draws, with real counts and freshness."""
    today = today or date.today()
    counts = pd.read_csv(counts_path(), dtype={"mdl": str})
    reports = counts["report_date"].nunique()
    latest = latest_known(counts)
    tables = sum(1 for r in csv.DictReader((VALIDATION_DIR / "sources.csv").open()) if r["source"] == "uscourts") \
        if (VALIDATION_DIR / "sources.csv").exists() else 3
    courts = _rows(Path(public_data_pdf.OUTPUT).parent / "district_names.csv")

    def item(id_, name, count, as_of, cadence, feeds):
        fill, status = freshness(as_of, cadence, today)
        return {"id": id_, "name": name, "count": count, "as_of": as_of.isoformat() if as_of else None,
                "freshness": fill, "status": status, "feeds": feeds}

    return [
        item("jpml", "JPML MDL reports", f"{reports} reports", latest, "monthly",
             ["MDL tracker", "Public data report"]),
        item("idb", "FJC federal cases", f"{public_case_count:,} cases", IDB_THROUGH, "quarterly",
             ["MDL tracker", "Compare a case", "Public data report"]),
        item("tables", "Court tables", f"{tables} tables", TABLES_THROUGH, "yearly", ["Public data report"]),
        item("courts", "Court names", f"{courts} courts", None, None, ["Compare a case"]),
        {**item("demo", "Demo portfolios", f"{case_count:,} cases", today, None,
                ["MDL tracker", "Compare a case", "Borrowing base"]),
         "status": "live", "detail": f"{firm_count} firms"},
    ]
