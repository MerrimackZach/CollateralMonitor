"""MDL tracker endpoint: GET /public/mdl-tracker (step 3 of the MDL tracker).

Joins three things the page shows side by side:
- momentum rows and sparkline series from validation/mdl_momentum.py
  (rules in docs/mdl_tracker_plan.md);
- each MDL's court and recovery so far from validation/mdl_profiles.py
  (Analysis B; only MDLs with 500+ cases in the federal court data have one);
- for a chosen firm, the present value of its cases in each MDL, as a share of
  the firm's total present value.

The files are read from public_data_pdf.OUTPUT, like the other public-data
endpoints. They are cached by modification time, so a refresh that rewrites
them (step 5) is picked up on the next request.
"""

import csv
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

import app.pipeline as pipeline
import app.public_data_pdf as public_data_pdf
from app.deps import SessionDep, get_firm_or_404
from app.public_data_content import map_label
from app.services import load_case_inputs
from engine.transition import LookupTransitionModel
from engine.valuation import value_portfolio

router = APIRouter(prefix="/public", tags=["public data"])

ROWS_FILE = "mdl_momentum.csv"
SERIES_FILE = "mdl_momentum_series.csv"
PROFILES_FILE = "mdl_profiles.csv"
PLAN = "docs/mdl_tracker_plan.md"  # the page links to the rules
MODEL = LookupTransitionModel()


class TrackerRow(BaseModel):
    mdl: str
    litigation: str
    short_name: str  # for tables and chips
    court: str | None  # the court with most of its cases in the federal data; None if not profiled
    pending: int
    total: int
    share_pending: float | None
    pending_year_ago: int | None
    change: int | None
    change_pct: float | None
    label: str  # Fast, Growing, Flat, Shrinking, New, Not enough history
    lane: str  # Emerging, Growing, Mature, Winding down
    first_listed: str
    series: list[int | None]  # pending at each of TrackerOut.report_dates; None where not listed
    recovery: float | None  # narrow recovery so far, from the federal court data
    recovery_cases: int | None  # resolved cases behind it
    firm_cases: int  # the chosen firm's cases in this MDL (0 when no firm is chosen)
    firm_value: Decimal
    firm_share: float  # of the firm's total present value


class TrackerOut(BaseModel):
    latest_report: str
    year_ago_report: str | None
    report_dates: list[str]
    mdls_tracked: int
    pending_total: int
    change_total: int  # summed over MDLs that have a year-earlier figure
    firm_id: int | None
    firm_name: str | None
    firm_value_total: Decimal | None
    firm_share_in_mdls: float | None  # share of the firm's value in any MDL (tracked or not)
    firm_share_untracked: float | None  # share in MDLs the tracker doesn't list
    plan: str
    data_source: str  # "live" after a refresh (validation/live), else "committed"
    rows: list[TrackerRow]


def _read(path: Path) -> list[dict]:
    with path.open(newline="") as fh:
        return list(csv.DictReader(fh))


@lru_cache(maxsize=4)
def _load(folder: str, profiles_folder: str, mtimes: tuple) -> tuple[list[dict], list[dict], dict[str, dict]]:
    """The three files, cached until any of them changes (mtimes is part of the key)."""
    base = Path(folder)
    profiles_path = Path(profiles_folder) / PROFILES_FILE
    profiles = {r["mdl"]: r for r in _read(profiles_path)} if profiles_path.exists() else {}
    return _read(base / ROWS_FILE), _read(base / SERIES_FILE), profiles


def tracker_folder() -> tuple[Path, str]:
    """Where the momentum files come from: a refresh's live copy if there is one."""
    live = pipeline.live_dir()
    if (live / ROWS_FILE).exists() and (live / SERIES_FILE).exists():
        return live, "live"
    return Path(public_data_pdf.OUTPUT), "committed"


def load_tracker_files() -> tuple[list[dict], list[dict], dict[str, dict], str]:
    base, source = tracker_folder()
    missing = [name for name in (ROWS_FILE, SERIES_FILE) if not (base / name).exists()]
    if missing:
        raise HTTPException(
            status_code=503,
            detail=f"{', '.join(missing)} not found: run python validation/mdl_momentum.py",
        )
    profiles_base = Path(public_data_pdf.OUTPUT)
    paths = [base / ROWS_FILE, base / SERIES_FILE, profiles_base / PROFILES_FILE]
    mtimes = tuple(p.stat().st_mtime if p.exists() else 0 for p in paths)
    return (*_load(str(base), str(profiles_base), mtimes), source)


def tracker_name(litigation: str) -> str:
    """A short name for the table: company suffixes and "Litigation" dropped, then the
    public-data page's map_label ("Uber Technologies, Inc., Passenger Sexual Assault
    Litigation" -> "Uber Passenger Sexual Assault")."""
    name = litigation.replace(" Technologies, Inc.,", "").replace(", Inc.", "")
    name = map_label(name, 40)
    return name.removesuffix(" Litigation")


def _int(x: str) -> int | None:
    return None if x in ("", None) else int(float(x))


def _float(x: str) -> float | None:
    return None if x in ("", None) else float(x)


def firm_exposure(session, firm) -> tuple[Decimal, dict[str, tuple[int, Decimal]]]:
    """The firm's total present value, and (case count, present value) per MDL docket."""
    cases = load_case_inputs(session, firm.name)
    result = value_portfolio(cases, MODEL)
    by_mdl: dict[str, tuple[int, Decimal]] = {}
    for case, valuation in zip(cases, result.case_valuations):
        if case.mdl_docket:
            count, value = by_mdl.get(case.mdl_docket, (0, Decimal(0)))
            by_mdl[case.mdl_docket] = (count + 1, value + valuation.present_value)
    return result.total_present_value, by_mdl


@router.get("/mdl-tracker", response_model=TrackerOut)
def mdl_tracker(session: SessionDep, firm_id: int | None = None) -> TrackerOut:
    rows, series, profiles, source = load_tracker_files()
    dates = sorted({s["report_date"] for s in series})
    pending_at = {(s["mdl"], s["report_date"]): int(s["pending"]) for s in series}

    firm, total, exposure = None, None, {}
    if firm_id is not None:
        firm = get_firm_or_404(session, firm_id)
        total, exposure = firm_exposure(session, firm)

    def share(value: Decimal) -> float:
        return float(value / total) if total else 0.0

    out_rows = []
    for r in rows:
        profile = profiles.get(r["mdl"], {})
        count, value = exposure.get(r["mdl"], (0, Decimal(0)))
        out_rows.append(TrackerRow(
            mdl=r["mdl"], litigation=r["litigation"], short_name=tracker_name(r["litigation"]),
            court=profile.get("court") or None, pending=int(r["pending"]), total=int(r["total"]),
            share_pending=_float(r["share_pending"]), pending_year_ago=_int(r["pending_year_ago"]),
            change=_int(r["change"]), change_pct=_float(r["change_pct"]), label=r["label"], lane=r["lane"],
            first_listed=r["first_listed"], series=[pending_at.get((r["mdl"], d)) for d in dates],
            recovery=_float(profile.get("narrow_recovery", "")),
            recovery_cases=_int(profile.get("resolved", "")),
            firm_cases=count, firm_value=value, firm_share=share(value),
        ))

    tracked = {r.mdl for r in out_rows}
    in_mdls = sum((v for _, v in exposure.values()), Decimal(0))
    untracked = sum((v for m, (_, v) in exposure.items() if m not in tracked), Decimal(0))
    return TrackerOut(
        latest_report=rows[0]["report_date"] if rows else (dates[-1] if dates else ""),
        year_ago_report=(rows[0]["year_ago_date"] or None) if rows else None,
        report_dates=dates, mdls_tracked=len(out_rows),
        pending_total=sum(r.pending for r in out_rows),
        change_total=sum(r.change for r in out_rows if r.change is not None),
        firm_id=firm.id if firm else None, firm_name=firm.name if firm else None,
        firm_value_total=total, firm_share_in_mdls=share(in_mdls) if firm else None,
        firm_share_untracked=share(untracked) if firm else None,
        plan=PLAN, data_source=source, rows=out_rows,
    )
