"""Read the JPML "Pending MDL Dockets by Actions Pending" reports into one table.

Run from the repository root (after download.py):

    python validation/jpml_parse.py

Reads every validation/raw/jpml_*.pdf, pulls one row per MDL (docket number,
litigation name, actions now pending, total actions), checks each report
against its own two summary lines, and writes validation/output/jpml_mdl_counts.csv
with one row per report date and MDL. The Roundup (MDL 2741) and Paraquat
(MDL 3004) case studies read from that file; Tableau can filter it too.

How a report's rows look once pypdf extracts the text (one MDL per line):

    CAN Vince Chhabria (U.S. District Judge) MDL -2741   IN RE: Roundup Products Liability Litigation 4,061 4,290

Three quirks are handled:
- the court code at the start is sometimes missing (at a page break);
- a long litigation name can wrap onto the next line;
- in the older, rotated reports the numbers can be glued to the name and to
  each other ("...Litigation993,624"). The name is taken off first: from a
  clean row for the same MDL in any report when there is one (needed when the
  name itself ends in digits, as in "...on August 5, 2015" + "77"), otherwise
  up to its last non-digit. The leftover digits are split every way that gives
  two well-formed numbers with pending <= total, and the report's own summary
  lines decide between splits. If two readings still fit, a second fact
  decides: total actions only ever grow, so a total larger than the same
  MDL's total in a later report is impossible. If that cannot settle it
  either, the script stops.
"""

from __future__ import annotations

import csv
import itertools
import re
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
RAW = HERE / "raw"
OUTPUT = HERE / "output" / "jpml_mdl_counts.csv"
CASE_STUDIES = {"2741": "Roundup", "3004": "Paraquat"}

NUMBER = r"\d{1,3}(?:,\d{3})*"  # 1,234,567 style
# How a count is printed: "0" alone, or no leading zero ("026" can only be 0 and 26).
WELL_FORMED = re.compile(r"0|[1-9]\d{0,2}(?:,\d{3})*")
REPORT_DATE = re.compile(r"Report Date:\s*(\d{1,2})/(\d{1,2})/(\d{4})")
ROW_START = re.compile(r"MDL\s*-\s*\d{3,4}\b")
HEAD = r"MDL\s*-\s*(?P<mdl>\d{3,4})\s+(?:IN RE:\s*)?"
HEAD_ONLY = re.compile(HEAD)
DIGITS = re.compile(r"\d[\d,]*\d|\d")
ROW = re.compile(rf"{HEAD}(?P<name>.+?)\s+(?P<pending>{NUMBER})\s+(?P<total>{NUMBER})\s*$")
GLUED = re.compile(rf"{HEAD}(?P<name>.*?[^\d\s,])\s*(?P<blob>\d[\d,]*\d)\s*$")
# The two summary lines on the last page, e.g.
#   "20 MDLs with 1,000 or more Pending Actions 10.81% 416,979 97.33%"
#   "43 MDLs with 1,000 or more Actions 23.24% 757,605 98.52%"
# The first counts MDLs with 1,000+ actions pending and adds up their pending
# actions; the second does the same for total actions.
PENDING_SUMMARY = re.compile(rf"^(?P<count>\d+)\s+MDLs with 1,000 or more Pending Actions\s+[\d.]+%\s+(?P<sum>{NUMBER})\b")
TOTAL_SUMMARY = re.compile(rf"^(?P<count>\d+)\s+MDLs with 1,000 or more Actions\s+[\d.]+%\s+(?P<sum>{NUMBER})\b")
MAX_WRAP = 3  # a row may continue over at most this many extra lines
MAX_COMBINATIONS = 4096  # glued rows: give up rather than try more splits than this


@dataclass
class Report:
    report_date: date
    rows: list[dict] = field(default_factory=list)
    summaries: dict[str, tuple[int, int]] = field(default_factory=dict)  # "pending"/"total": (count, sum)
    resolved: list[str] = field(default_factory=list)  # MDLs whose glued numbers the summaries settled


def to_int(text: str) -> int:
    return int(text.replace(",", ""))


def splits(blob: str) -> list[tuple[int, int]]:
    """Every way to cut glued digits into (pending, total): both printed the way counts are
    printed (commas every three digits, no leading zero) and pending <= total."""
    found = []
    for cut in range(1, len(blob)):
        left, right = blob[:cut], blob[cut:]
        if WELL_FORMED.fullmatch(left) and WELL_FORMED.fullmatch(right) and to_int(left) <= to_int(right):
            found.append((to_int(left), to_int(right)))
    return found


def report_date(lines: list[str]) -> date:
    found = next((REPORT_DATE.search(line) for line in lines if REPORT_DATE.search(line)), None)
    if found is None:
        raise ValueError("no 'Report Date:' line")
    month, day, year = (int(g) for g in found.groups())
    return date(year, month, day)


def clean_totals(lines: list[str]) -> dict[str, int]:
    """Total actions by MDL, from the rows of a report that read cleanly."""
    totals = {}
    for line in lines:
        match = ROW.search(" ".join(line.split()))
        if match:
            totals[match["mdl"]] = to_int(match["total"])
    return totals


def later_totals(texts: list[list[str]], when: date) -> dict[str, int]:
    """For each MDL, its total in the first report after `when` where its row reads cleanly."""
    dated = sorted((report_date(lines), lines) for lines in texts)
    out: dict[str, int] = {}
    for day, lines in dated:
        if day > when:
            for mdl, total in clean_totals(lines).items():
                out.setdefault(mdl, total)
    return out


def known_names(lines: list[str]) -> dict[str, str]:
    """Litigation names from the rows of a report that read cleanly, by MDL."""
    names = {}
    for line in lines:
        match = ROW.search(" ".join(line.split()))
        if match:
            names[match["mdl"]] = " ".join(match["name"].split())
    return names


def parse_lines(lines: list[str], names: dict[str, str] | None = None,
                later: dict[str, int] | None = None) -> Report:
    """Turn the text lines of one report into a Report, resolving glued rows.

    names: litigation names by MDL from clean rows in other reports, used to
    take the name off a glued row whose name ends in digits.
    later: each MDL's total in a later report (see later_totals), used only
    when the summary lines leave more than one reading of glued numbers.
    """
    names = {**(names or {}), **known_names(lines)}
    report = Report(report_date(lines))

    unreadable = []
    i = 0
    while i < len(lines):
        line = " ".join(lines[i].split())
        for key, pattern in (("pending", PENDING_SUMMARY), ("total", TOTAL_SUMMARY)):
            summary = pattern.match(line)
            if summary:
                report.summaries[key] = (int(summary["count"]), to_int(summary["sum"]))
        if ROW_START.search(line):
            text, extra = line, 0
            while (not _readable(text, names) and extra < MAX_WRAP
                   and i + extra + 1 < len(lines)
                   and not ROW_START.search(lines[i + extra + 1])):  # never swallow the next MDL
                extra += 1
                text = f"{text} {' '.join(lines[i + extra].split())}"
            try:
                report.rows.append(_read_row(text, line, names))
            except ValueError as err:
                unreadable.append(str(err))
            i += extra
        i += 1

    if unreadable:  # report every unreadable row at once, not just the first
        raise ValueError(f"{report.report_date}: " + "; ".join(unreadable))
    mdls = [r["mdl"] for r in report.rows]
    duplicates = sorted({m for m in mdls if mdls.count(m) > 1})
    if duplicates:
        raise ValueError(f"{report.report_date}: MDLs listed twice: {duplicates}")
    _resolve_glued(report, later or {})
    bad = [r["mdl"] for r in report.rows if r["pending"] > r["total"]]
    if bad:
        raise ValueError(f"{report.report_date}: pending above total for MDL {bad}")
    return report


def _name_and_digits(text: str, names: dict[str, str]) -> tuple[str, str] | None:
    """Split a glued row into (name, digits): by its known name, else up to its last non-digit."""
    head = HEAD_ONLY.search(text)
    rest = text[head.end():].strip()
    name = names.get(head["mdl"])
    if name and rest.startswith(name) and DIGITS.fullmatch(rest[len(name):].strip()):
        return name, rest[len(name):].strip()
    glued = GLUED.search(text)
    return (" ".join(glued["name"].split()), glued["blob"]) if glued else None


def _readable(text: str, names: dict[str, str]) -> bool:
    return bool(ROW.search(text)) or _name_and_digits(text, names) is not None


def _read_row(text: str, first_line: str, names: dict[str, str]) -> dict:
    match = ROW.search(text)
    if match:
        return {"mdl": match["mdl"], "litigation": " ".join(match["name"].split()),
                "pending": to_int(match["pending"]), "total": to_int(match["total"])}
    parts = _name_and_digits(text, names)
    options = splits(parts[1]) if parts else []
    if not options:
        raise ValueError(f"could not read the MDL row starting: {first_line!r}")
    row = {"mdl": HEAD_ONLY.search(text)["mdl"], "litigation": parts[0], "pending": None, "total": None}
    if len(options) == 1:
        row["pending"], row["total"] = options[0]
    else:
        row["options"] = options
    return row


def _resolve_glued(report: Report, later: dict[str, int]) -> None:
    """Pick the one split of each ambiguous glued row that makes both summaries match.

    If more than one reading fits the summaries, readings whose total is above
    the MDL's total in a later report are dropped (totals never shrink).
    """
    open_rows = [r for r in report.rows if "options" in r]
    if not open_rows:
        return
    combos = 1
    for row in open_rows:
        combos *= len(row["options"])
    if combos > MAX_COMBINATIONS or len(report.summaries) < 2:
        raise ValueError(f"{report.report_date}: cannot settle glued numbers for MDL "
                         f"{[r['mdl'] for r in open_rows]}")
    fits = []
    for choice in itertools.product(*(r["options"] for r in open_rows)):
        for row, (pending, total) in zip(open_rows, choice, strict=True):
            row["pending"], row["total"] = pending, total
        if not check(report):
            fits.append(choice)
    if len(fits) > 1:
        fits = [choice for choice in fits
                if all(total <= later.get(row["mdl"], total)
                       for row, (_, total) in zip(open_rows, choice, strict=True))]
    if len(fits) != 1:
        raise ValueError(f"{report.report_date}: {len(fits)} ways to read the glued numbers for MDL "
                         f"{[r['mdl'] for r in open_rows]} match the summaries and later totals; need exactly 1")
    for row, (pending, total) in zip(open_rows, fits[0], strict=True):
        row["pending"], row["total"] = pending, total
        del row["options"]
        report.resolved.append(row["mdl"])


def check(report: Report) -> list[str]:
    """Problems found by comparing our rows with the report's own summary lines."""
    problems = []
    for key in ("pending", "total"):
        if key not in report.summaries:
            problems.append(f"no '1,000 or more' summary line for {key} actions")
            continue
        big = [r[key] for r in report.rows if r[key] is not None and r[key] >= 1000]
        ours = (len(big), sum(big))
        if ours != report.summaries[key]:
            problems.append(f"MDLs with 1,000+ {key} actions: report says {report.summaries[key]}, our rows give {ours}")
    return problems


def read_pdf_lines(path: Path) -> list[str]:
    """Text lines of a PDF, in pypdf's default mode.

    Layout mode would keep columns apart, but it drops text that is rotated
    against the page, and the older reports are rotated pages: it returned no
    text at all for them. Default mode reads everything; glued rows are
    handled in parse_lines.
    """
    from pypdf import PdfReader  # imported here so most tests need no PDF library

    reader = PdfReader(path)
    return [line for page in reader.pages for line in (page.extract_text() or "").splitlines()]


def write_csv(reports: list[Report], path: Path = OUTPUT) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = [
        {"report_date": r.report_date.isoformat(), **row}
        for r in sorted(reports, key=lambda r: r.report_date)
        for row in sorted(r.rows, key=lambda row: int(row["mdl"]))
    ]
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["report_date", "mdl", "litigation", "pending", "total"],
                                lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


def main(raw: Path = RAW, output: Path = OUTPUT) -> int:
    pdfs = sorted(raw.glob("jpml_*.pdf"))
    if not pdfs:
        print(f"no jpml_*.pdf files in {raw}: run validation/download.py first")
        return 1
    texts = {pdf: read_pdf_lines(pdf) for pdf in pdfs}
    names: dict[str, str] = {}
    for lines in texts.values():  # first pass: names from every clean row in every report
        names.update(known_names(lines))
    reports, problems, failed = [], 0, []
    header = "  ".join(f"{name:>17}" for name in CASE_STUDIES.values())
    print(f"{'report':<10} {'MDLs':>5}  {'check':<6} {header}   (pending / total)")
    for pdf in pdfs:
        try:
            report = parse_lines(texts[pdf], names, later_totals(list(texts.values()), report_date(texts[pdf])))
        except ValueError as err:  # keep going, so one run lists every problem
            print(f"FAILED {pdf.name}: {err}")
            failed.append(pdf.name)
            continue
        issues = check(report)
        problems += len(issues)
        by_mdl = {r["mdl"]: r for r in report.rows}
        cells = "  ".join(
            f"{by_mdl[m]['pending']:>7,} / {by_mdl[m]['total']:>7,}" if m in by_mdl else f"{'-':>17}"
            for m in CASE_STUDIES
        )
        note = f"  glued numbers settled by the summaries: MDL {', '.join(report.resolved)}" if report.resolved else ""
        print(f"{report.report_date} {len(report.rows):>5}  {'ok' if not issues else 'CHECK':<6} {cells}{note}")
        for issue in issues:
            print(f"    {pdf.name}: {issue}")
        reports.append(report)
    if failed:
        print(f"\n{len(failed)} report(s) could not be read; no CSV written.")
        return 1
    count = write_csv(reports, output)
    shown = output.relative_to(HERE.parent) if output.is_relative_to(HERE.parent) else output
    print(f"\nwrote {shown} ({count:,} rows from {len(reports)} reports)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
