"""Extract a slim working copy of the FJC IDB civil file.

Run from the repository root (after download.py and unzipping):

    python validation/extract_idb.py

Reads validation/raw/cv22to26.sas7bdat (about 2.2 million cases, 46 columns)
in chunks, keeps only the columns the analysis needs, and writes
validation/raw/idb_civil_slim.csv.gz. Party names (PLT, DEF) are never
written. Codes are kept exactly as the FJC publishes them (including -8 for
"missing"); cleaning and labeling happen in the analysis step, so this file is
a faithful subset of the original.

It also prints counts of the key coded fields, to compare with the codebook.
"""

from __future__ import annotations

import gzip
import sys
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "raw" / "cv22to26.sas7bdat"
DEST = HERE / "raw" / "idb_civil_slim.csv.gz"
CHUNK_ROWS = 200_000

KEEP = [
    "CIRCUIT",  # federal circuit (0 = D.C.)
    "DISTRICT",  # district court code
    "OFFICE",  # office within the district
    "DOCKET",  # docket number (with DISTRICT and OFFICE, identifies the case)
    "ORIGIN",  # how the case arrived (original filing, removal, MDL transfer, ...)
    "FILEDATE",  # date filed
    "FDATEUSE",  # filing month as the AO counts it in published tables
    "JURIS",  # basis of jurisdiction (federal question, diversity, ...)
    "NOS",  # nature of suit: the case category code
    "CLASSACT",  # class action demanded at filing
    "MDLDOCK",  # MDL docket number, when part of an MDL
    "TRANSDAT",  # date transferred
    "TERMDATE",  # date terminated (not meaningful on pending records: see STATUSCD)
    "TDATEUSE",  # termination month as the AO counts it in published tables
    "TRCLACT",  # class action at termination
    "PROCPROG",  # procedural progress: how far the case got
    "DISP",  # disposition: how the case ended
    "JUDGMENT",  # judgment for plaintiff, defendant, both
    "PROSE",  # parties without a lawyer: 0 none, 1 plaintiff, 2 defendant, 3 both
    "PRETRIAL",  # pretrial conference date
    "TRIBEGAN",  # trial start date
    "STATUSCD",  # L = terminated record, S = pending record
    "TAPEYEAR",  # fiscal year of the release; 2099 on pending records
]
NAME_COLUMNS = {"PLT", "DEF"}
DATE_COLUMNS = ["FILEDATE", "FDATEUSE", "TRANSDAT", "TERMDATE", "TDATEUSE", "PRETRIAL", "TRIBEGAN"]
COUNTED = ["STATUSCD", "TAPEYEAR", "ORIGIN", "DISP", "PROCPROG", "CLASSACT"]

assert not NAME_COLUMNS & set(KEEP), "party names must never be extracted"


@dataclass
class Summary:
    rows: int = 0
    pending: int = 0  # rows with no termination date
    counts: dict[str, Counter] = field(default_factory=lambda: {c: Counter() for c in COUNTED})


def extract_chunks(chunks: Iterable[pd.DataFrame], dest: Path) -> Summary:
    """Write the KEEP columns of every chunk to one gzip CSV; return counts."""
    summary = Summary()
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    try:
        with gzip.open(part, "wt", encoding="utf-8", newline="") as out:
            first = True
            for chunk in chunks:
                missing = [c for c in KEEP if c not in chunk.columns]
                if missing:
                    raise ValueError(f"columns not in the source file: {missing}")
                slim = chunk[KEEP]
                slim.to_csv(out, header=first, index=False, date_format="%Y-%m-%d")
                first = False
                summary.rows += len(slim)
                summary.pending += int(slim["TERMDATE"].isna().sum())
                for col in COUNTED:
                    summary.counts[col].update(slim[col].astype("string").fillna("<empty>"))
        if summary.rows == 0:
            raise ValueError("the source file had no rows")
        part.replace(dest)
    finally:
        part.unlink(missing_ok=True)
    return summary


def read_sas_chunks(path: Path, rows: int = CHUNK_ROWS) -> Iterable[pd.DataFrame]:
    with pd.read_sas(path, format="sas7bdat", chunksize=rows, encoding="latin-1") as reader:
        yield from reader


def report(summary: Summary) -> str:
    lines = [f"rows: {summary.rows:,}", f"no termination date: {summary.pending:,}"]
    for col, counter in summary.counts.items():
        lines.append(f"\n{col}")
        for value, n in sorted(counter.items(), key=lambda kv: -kv[1]):
            lines.append(f"  {value:<10} {n:>10,}")
    return "\n".join(lines)


def main() -> int:
    if not SOURCE.exists():
        print(f"{SOURCE} not found: run download.py, then unzip cv22to26.zip into validation/raw/")
        return 1
    print(f"reading {SOURCE.name} in chunks of {CHUNK_ROWS:,} rows ...")
    summary = extract_chunks(read_sas_chunks(SOURCE), DEST)
    print(report(summary))
    print(f"\nwrote {DEST} ({DEST.stat().st_size / 1e6:.0f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
