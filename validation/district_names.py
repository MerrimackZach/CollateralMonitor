"""Court names for the IDB DISTRICT codes, read from the FJC codebook.

Run from the repository root (after download.py):

    python validation/district_names.py

Reads the DISTRICT code table in validation/raw/civil_codebook_1988_forward.pdf
and writes validation/district_names.csv (code, name). That file is small and
committed, so later scripts and the dashboard do not need the PDF.
"""

from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CODEBOOK = HERE / "raw" / "civil_codebook_1988_forward.pdf"
NAMES = HERE / "district_names.csv"
MIN_CODES = 90  # 94 federal districts; fewer than this means the table was misread

# A code is two characters (digit, then digit or capital letter) at the start of
# the line or after a space, followed by " - ". Each line of the table holds two.
ENTRY = re.compile(r"(?:^|(?<=\s))([0-9][0-9A-Z]) - ")
DIRECTIONS = {"Northern": "N.D.", "Southern": "S.D.", "Eastern": "E.D.", "Western": "W.D.",
              "Middle": "M.D.", "Central": "C.D."}


def short_name(raw: str) -> str:
    """"California - Northern" -> "N.D. California"; "Arizona" -> "D. Arizona"."""
    parts = [p.strip() for p in re.split(r"\s+-\s+", raw.strip()) if p.strip()]
    if len(parts) == 2 and parts[1] in DIRECTIONS:
        return f"{DIRECTIONS[parts[1]]} {parts[0]}"
    if len(parts) == 1:
        return f"D. {parts[0]}"
    return ", ".join(parts)


def district_table(text: str) -> str:
    """The codebook text between the DISTRICT field and the next field (OFFICE)."""
    end = text.find("(OFFICE)")
    start = text.rfind("(DISTRICT)", 0, end)
    if end < 0 or start < 0:
        raise ValueError("could not find the DISTRICT code table in the codebook")
    return text[start:end]


def parse(text: str) -> dict[str, str]:
    names = {}
    for line in district_table(text).splitlines():
        matches = list(ENTRY.finditer(line))
        for i, m in enumerate(matches):
            end = matches[i + 1].start() if i + 1 < len(matches) else len(line)
            names[m.group(1)] = short_name(line[m.end():end])
    return names


def codebook_text(path: Path) -> str:
    from pypdf import PdfReader

    return "\n".join(page.extract_text() or "" for page in PdfReader(path).pages)


def main(codebook: Path | None = None, out: Path | None = None, min_codes: int = MIN_CODES) -> int:
    codebook, out = codebook or CODEBOOK, out or NAMES
    if not codebook.exists():
        print(f"{codebook} not found: run validation/download.py first")
        return 1
    names = parse(codebook_text(codebook))
    if len(names) < min_codes:
        print(f"only {len(names)} district codes found (expected at least {min_codes}): {sorted(names)}")
        return 1
    with out.open("w", newline="") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(["code", "name"])
        writer.writerows(sorted(names.items()))
    print(f"wrote {out.name}: {len(names)} districts, e.g. 3C = {names.get('3C')}, 71 = {names.get('71')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
