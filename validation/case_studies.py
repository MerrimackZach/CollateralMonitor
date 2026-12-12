"""Mass-tort case studies: Roundup (MDL 2741) and Paraquat (MDL 3004).

Run from the repository root (after jpml_parse.py, and extract_idb.py for the
IDB part):

    python validation/case_studies.py

Writes:
    validation/output/case_study_mdl.csv  each MDL's pending, total, resolved and
                                          resolved share at every JPML report
    validation/output/case_study_idb.csv  what the FJC IDB holds for the same MDLs, and
                                          why it cannot show their outcomes
    docs/case_studies.md                  the write-up, with every number computed here

"Resolved" means total actions minus actions still pending: cases that have
left the MDL by settlement, dismissal, or being sent back to their home court.
The JPML reports do not say which. The IDB cannot fill that gap for these two
MDLs: the records carrying their docket numbers are almost all the closing
entries in the courts that sent cases in ("MDL transfer"), while the cases
inside the MDL court rarely carry a docket number. The IDB part measures both
facts so the write-up can state them. Neither source counts state-court cases
or unfiled claims.
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
COUNTS = HERE / "output" / "jpml_mdl_counts.csv"
MDL_OUT = HERE / "output" / "case_study_mdl.csv"
IDB_OUT = HERE / "output" / "case_study_idb.csv"
DOC = HERE.parent / "docs" / "case_studies.md"
STUDIES = {"2741": "Roundup", "3004": "Paraquat"}
MDL_COURTS = {"2741": ("71", "N.D. Cal."), "3004": ("54", "S.D. Ill.")}  # district code, short name
TRANSFER_CODES = {0, 10}  # DISP: transfer to another district, MDL transfer
YEAR_DAYS = 350  # "a year earlier": the latest report at least this many days back (dates vary)


def mdl_table(counts: pd.DataFrame, mdls: dict[str, str] = STUDIES) -> pd.DataFrame:
    """Rows for the chosen MDLs, with resolved = total - pending and its share of total."""
    table = counts[counts["mdl"].astype(str).isin(mdls)].copy()
    table["mdl"] = table["mdl"].astype(str)
    table.insert(1, "name", table["mdl"].map(mdls))
    table["resolved"] = table["total"] - table["pending"]
    table["resolved_share"] = (table["resolved"] / table["total"]).round(4)
    return table.sort_values(["mdl", "report_date"]).reset_index(drop=True)


def summarize(table: pd.DataFrame, mdl: str) -> dict:
    """Headline numbers for one MDL from its rows in mdl_table."""
    rows = table[table["mdl"] == mdl].sort_values("report_date")
    if rows.empty:
        raise ValueError(f"MDL {mdl} is not in the JPML counts")
    first, last = rows.iloc[0], rows.iloc[-1]
    peak = rows.loc[rows["pending"].idxmax()]
    last_day = date.fromisoformat(last["report_date"])
    year_ago = rows[rows["report_date"].map(lambda d: (last_day - date.fromisoformat(d)).days >= YEAR_DAYS)]
    base = year_ago.iloc[-1] if not year_ago.empty else None
    return {
        "mdl": mdl,
        "name": first["name"],
        "first": first.to_dict(),
        "last": last.to_dict(),
        "peak_pending": int(peak["pending"]),
        "peak_date": peak["report_date"],
        "year_base_date": None if base is None else base["report_date"],
        "new_actions_last_year": None if base is None else int(last["total"] - base["total"]),
        "resolved_last_year": None if base is None else int(last["resolved"] - base["resolved"]),
    }


def idb_table(df: pd.DataFrame, mdls: dict[str, str] = STUDIES) -> pd.DataFrame:
    """For each MDL, from cleaned IDB records (idb_analysis.clean):

    - records carrying its docket number, how many closed by a transfer
      (DISP 0 or 10), and median months from filing to closing;
    - in the MDL's own court, its MDL product-liability records and how many
      carry any MDL docket number at all.
    """
    rows = []
    for mdl, name in mdls.items():
        tagged = df[df["mdl_docket"] == mdl]
        closed = tagged[tagged["terminated"]]
        months = closed["months"].dropna()
        district, court = MDL_COURTS[mdl]
        in_court = df[(df["district"] == district) & df["mdl"] & df["case_group"].eq("product liability")]
        rows.append({
            "mdl": mdl, "name": name,
            "tagged_records": len(tagged), "tagged_closed": len(closed),
            "tagged_closed_by_transfer": int(closed["disp"].isin(TRANSFER_CODES).sum()),
            "median_months_to_close": round(float(months.median()), 1) if len(months) else None,
            "mdl_court": court,
            "court_mdl_records": len(in_court),
            "court_records_with_docket": int(in_court["mdl_docket"].notna().sum()),
        })
    return pd.DataFrame(rows)


def _pct(x: float) -> str:
    return f"{100 * x:.1f}%"


def write_markdown(summaries: list[dict], idb: pd.DataFrame | None, path: Path = DOC,
                   today: date | None = None) -> None:
    lines = [
        "# Mass-tort case studies: Roundup and Paraquat",
        "",
        f"Generated by `python validation/case_studies.py` on {(today or date.today()).isoformat()}. "
        "Public data: JPML pending-MDL reports and the FJC Integrated Database.",
        "",
        "An MDL (multidistrict litigation) gathers similar federal cases before one judge. Each JPML report "
        "gives, for every MDL, the actions still **pending** and the **total** ever transferred in. "
        "**Resolved** = total minus pending: cases that have left, by settlement, dismissal or being sent "
        "back to their home court. Its share of the total is the clearest public sign of how far along a "
        "mass tort is.",
        "",
        "## Life cycle in the JPML reports",
        "",
        "| MDL | First report | Pending / total | Resolved | Latest report | Pending / total | Resolved | "
        "Peak pending |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for s in summaries:
        f, la = s["first"], s["last"]
        lines.append(
            f"| {s['name']} ({s['mdl']}) | {f['report_date']} | {f['pending']:,} / {f['total']:,} | "
            f"{_pct(f['resolved_share'])} | {la['report_date']} | {la['pending']:,} / {la['total']:,} | "
            f"{_pct(la['resolved_share'])} | {s['peak_pending']:,} ({s['peak_date']}) |"
        )
    lines += ["", f"In roughly the last year (from the latest report at least {YEAR_DAYS} days earlier):", ""]
    for s in summaries:
        if s["year_base_date"] is None:
            lines.append(f"- **{s['name']}**: fewer than 12 months of reports.")
        else:
            lines.append(
                f"- **{s['name']}**: {s['new_actions_last_year']:,} new actions and "
                f"{s['resolved_last_year']:,} resolved (since {s['year_base_date']})."
            )
    if idb is not None:
        lines += [
            "",
            "## Why the FJC Integrated Database cannot show how these cases ended",
            "",
            "| MDL | IDB records with its docket number | Closed by transfer | Median months, filing to "
            "closing | MDL court | MDL product-liability records there | With any MDL docket number |",
            "|---|---|---|---|---|---|---|",
        ]
        for _, r in idb.iterrows():
            share = r["tagged_closed_by_transfer"] / r["tagged_closed"] if r["tagged_closed"] else 0.0
            lines.append(
                f"| {r['name']} ({r['mdl']}) | {r['tagged_records']:,} | "
                f"{r['tagged_closed_by_transfer']:,} of {r['tagged_closed']:,} ({_pct(share)}) | "
                f"{r['median_months_to_close']} | {r['mdl_court']} | {r['court_mdl_records']:,} | "
                f"{r['court_records_with_docket']:,} |"
            )
        lines += [
            "",
            "When a case filed in another federal court is sent into an MDL, the sending court closes its "
            "record with the disposition \"MDL transfer\", and that closing record carries the MDL's docket "
            "number. Those are almost all of the records above, which is why they close within weeks: they "
            "show cases arriving in the MDL, not ending. The cases then continue in the MDL court, where "
            "almost none of the MDL records carry a docket number, so they cannot be tied to Roundup or "
            "Paraquat rather than to the court's other MDLs. Outcomes for these MDLs would need the MDL "
            "court's own docket (PACER) or settlement-program reports; the JPML counts above are the "
            "reliable public view.",
        ]
    else:
        lines += ["", "_IDB section skipped: validation/raw/idb_civil_slim.csv.gz not found._"]
    lines += [
        "",
        "## What this means for a lender",
        "",
        "- A firm whose cases sit in an MDL that is still growing and barely resolving is years from "
        "payment: its cash flows depend on a global settlement that has not happened yet.",
        "- When the resolved share starts rising quickly, the MDL is paying out or closing cases, and the "
        "timing risk shortens; the question becomes the size of each claimant's share.",
        "- The model's stage table treats a mass tort as one case with a single expected resolution date. "
        "These life cycles show resolution arriving in waves across thousands of cases, which is why the "
        "simulation's correlation settings matter: cases in one MDL tend to resolve together.",
        "",
        "## Limits",
        "",
        "- Federal MDLs only: state-court cases (large for Roundup) and claims never filed are not counted.",
        "- Public data covers every case; a lender funds only cases it judged strong.",
        "- Two 2022 reports had numbers run together in the PDF text; each was settled by the report's own "
        "summary lines (see `validation/jpml_parse.py`).",
        "",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines))


def main(counts_path: Path = COUNTS, slim: Path | None = None, today: date | None = None) -> int:
    if not counts_path.exists():
        print(f"{counts_path} not found: run validation/jpml_parse.py first")
        return 1
    table = mdl_table(pd.read_csv(counts_path, dtype={"mdl": str}))
    table.to_csv(MDL_OUT, index=False, lineterminator="\n")
    summaries = [summarize(table, mdl) for mdl in STUDIES]
    for s in summaries:
        print(f"{s['name']:<9} {s['first']['report_date']} resolved {_pct(s['first']['resolved_share']):>6}  ->  "
              f"{s['last']['report_date']} resolved {_pct(s['last']['resolved_share']):>6}  "
              f"(peak pending {s['peak_pending']:,} on {s['peak_date']})")

    import idb_analysis  # same folder; imported here so the JPML part never needs the IDB

    slim = slim or idb_analysis.SOURCE
    idb = None
    if slim.exists():
        idb = idb_table(idb_analysis.load(slim))
        idb.to_csv(IDB_OUT, index=False, lineterminator="\n")
        print(idb.to_string(index=False))
    else:
        print(f"{slim} not found: IDB part skipped")
    write_markdown(summaries, idb, DOC, today=today)
    print(f"wrote {MDL_OUT.name}, {IDB_OUT.name if idb is not None else '(no IDB table)'}, docs/{DOC.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
