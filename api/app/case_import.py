"""Check a firm's case spreadsheet (CSV) before anything is saved (docs/case_import.md).

Pure: CSV text in, a report out. No database. The API (step 2) saves the rows only when the report has no errors,
all of them or none.

What it checks, in order:
1. The file: size, rows, and that it is readable CSV with a header row.
2. The columns: only the template's columns are accepted. A column that looks like it holds people or court
   records (client, plaintiff, docket, case number, SSN, address...) is refused by name, with a reason, so real
   identifying data never gets in by accident. Any other unknown column is refused too: strict is safer.
3. Every cell of every row: the right kind of value, mapped onto the app's own names (the firm's "Mediation"
   becomes settlement_talks), and nothing that looks like a docket number, email, phone or SSN.
4. The file as a whole: the same firm reference twice is an error; the same case details twice is a warning.

Warnings (possible duplicates, stale cases) don't block an import; errors do. Every message names its line.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

MAX_BYTES = 2_000_000
MAX_ROWS = 5_000

REQUIRED = ("case_type", "stage", "filed_date", "projected_fee", "jurisdiction")
OPTIONAL = ("reference", "mdl_docket", "fee_share", "stage_date")
COLUMNS = REQUIRED + OPTIONAL

TEMPLATE = (
    ",".join(COLUMNS) + "\n"
    "pi,discovery,2024-03-15,150000,NY,C-0001,,1,2025-01-10\n"
    "mass_tort,filed,2025-06-02,40000,TX,C-0002,2738,0.6667,\n"
    "class_action,settlement_talks,2022-11-30,2500000,CA,C-0003,,0.4,2026-05-01\n"
)

# Column names that suggest identifying data. Matched on the tidied name (lowercase, letters only).
SENSITIVE_COLUMNS = {
    "client": "client names", "plaintiff": "party names", "defendant": "party names", "claimant": "party names",
    "party": "party names", "name": "names", "firstname": "names", "lastname": "names", "caption": "case captions",
    "docket": "docket numbers", "casenumber": "court case numbers", "caseno": "court case numbers",
    "courtnumber": "court case numbers", "indexnumber": "court case numbers", "ssn": "Social Security numbers",
    "socialsecurity": "Social Security numbers", "dob": "dates of birth", "birth": "dates of birth",
    "address": "addresses", "street": "addresses", "zip": "addresses", "phone": "phone numbers",
    "email": "email addresses", "notes": "free-text notes", "description": "free-text notes",
    "attorney": "people's names", "lawyer": "people's names", "judge": "people's names",
}
# Header spellings accepted for template columns
COLUMN_ALIASES = {
    "type": "case_type", "casetype": "case_type", "stage": "stage", "status": "stage", "filed": "filed_date",
    "fileddate": "filed_date", "datefiled": "filed_date", "filingdate": "filed_date", "fee": "projected_fee",
    "projectedfee": "projected_fee", "expectedfee": "projected_fee", "state": "jurisdiction",
    "jurisdiction": "jurisdiction", "reference": "reference", "ref": "reference", "firmreference": "reference",
    "internalid": "reference", "mdl": "mdl_docket", "mdldocket": "mdl_docket", "mdlnumber": "mdl_docket",
    "feeshare": "fee_share", "share": "fee_share", "stagedate": "stage_date", "stageentered": "stage_date",
    "stageentereddate": "stage_date",
}

CASE_TYPES = {
    "pi": "pi", "personal injury": "pi", "personalinjury": "pi", "single-event pi": "pi",
    "class_action": "class_action", "class action": "class_action", "classaction": "class_action", "class": "class_action",
    "mass_tort": "mass_tort", "mass tort": "mass_tort", "masstort": "mass_tort",
}
# The firm's own words for each stage. A firm can add its own with stage_names when checking.
STAGES = {
    "filed": "filed", "pleadings": "filed", "pleading": "filed", "complaint filed": "filed", "pre-discovery": "filed",
    "discovery": "discovery", "fact discovery": "discovery", "expert discovery": "discovery",
    "depositions": "discovery",
    "settlement_talks": "settlement_talks", "settlement talks": "settlement_talks", "settlement": "settlement_talks",
    "mediation": "settlement_talks", "negotiation": "settlement_talks", "negotiations": "settlement_talks",
}
STATES = set(
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK "
    "OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split()
)

# Values that look like identifying data, wherever they appear
LOOKS_LIKE = (
    (re.compile(r"\b\d{1,2}:\d{2}-[a-z]{2,4}-\d{2,6}\b", re.I), "a federal docket number"),
    (re.compile(r"\b\d{2,4}-(?:cv|cr|md|bk|ap)-\d{2,6}\b", re.I), "a docket number"),
    (re.compile(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", re.I), "an email address"),
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "a Social Security number"),
    (re.compile(r"\(?\b\d{3}\)?[-. ]\d{3}[-. ]\d{4}\b"), "a phone number"),
)
REFERENCE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$")
MDL = re.compile(r"^\d{3,4}$")

STALE_FILED_YEARS = 6  # still at "filed" this long after filing
STALE_STAGE_YEARS = 3  # in the same stage this long


@dataclass(frozen=True)
class Issue:
    line: int  # the spreadsheet's line number: 1 is the header
    column: str | None
    message: str


@dataclass(frozen=True)
class ImportRow:
    line: int
    case_type: str
    stage: str
    filed_date: date
    projected_fee: Decimal
    jurisdiction: str
    reference: str | None = None
    mdl_docket: str | None = None
    fee_share: Decimal = Decimal(1)
    stage_date: date | None = None


@dataclass
class ImportReport:
    rows: list[ImportRow] = field(default_factory=list)
    errors: list[Issue] = field(default_factory=list)
    warnings: list[Issue] = field(default_factory=list)
    columns: dict[str, str] = field(default_factory=dict)  # the file's header -> the template column

    @property
    def ok(self) -> bool:
        return not self.errors


def _tidy(name: str) -> str:
    return re.sub(r"[^a-z]", "", name.lower())


def read_columns(headers: list[str]) -> tuple[dict[str, str], list[Issue]]:
    """Map each header to a template column; refuse sensitive and unknown ones."""
    mapping: dict[str, str] = {}
    issues: list[Issue] = []
    for header in headers:
        tidy = _tidy(header)
        if not tidy:
            issues.append(Issue(1, header, "A column has no name"))
            continue
        target = COLUMN_ALIASES.get(tidy) or (header.strip().lower() if header.strip().lower() in COLUMNS else None)
        if target is None:
            reason = next((why for key, why in SENSITIVE_COLUMNS.items() if key in tidy), None)
            if reason:
                issues.append(Issue(1, header, f"Column '{header}' looks like it holds {reason}. Remove it: the app "
                                               "needs no identifying information (docs/case_import.md)"))
            else:
                issues.append(Issue(1, header, f"Unknown column '{header}'. Use only: {', '.join(COLUMNS)}"))
            continue
        if target in mapping.values():
            issues.append(Issue(1, header, f"Two columns both mean {target}"))
            continue
        mapping[header] = target
    for needed in REQUIRED:
        if needed not in mapping.values():
            issues.append(Issue(1, needed, f"Missing the required column {needed}"))
    return mapping, issues


def _date(text: str) -> date:
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    raise ValueError("Use a date like 2024-03-15 or 3/15/2024")


def _money(text: str) -> Decimal:
    try:
        value = Decimal(text.replace("$", "").replace(",", "").strip())
    except InvalidOperation:
        raise ValueError("Use a number like 150000 or $150,000") from None
    if not value.is_finite() or value <= 0:
        raise ValueError("Must be more than 0")
    if value >= Decimal("1e12"):
        raise ValueError("Too large")
    return value.quantize(Decimal("0.01"))


def _share(text: str) -> Decimal:
    raw = text.strip()
    percent = raw.endswith("%")
    try:
        value = Decimal(raw.rstrip("%").strip())
    except InvalidOperation:
        raise ValueError("Use a share like 0.6667 or 66.67%") from None
    if percent or value > 1:
        value = value / 100  # 66.67% or 66.67 both mean two-thirds
    if not value.is_finite() or value <= 0 or value > 1:
        raise ValueError("Must be more than 0 and at most 1 (or 100%)")
    return value.quantize(Decimal("0.0001"))


def check_row(line: int, cells: dict[str, str], *, today: date, stage_names: dict[str, str]) -> tuple[ImportRow | None,
                                                                                                         list[Issue]]:
    """One row: every cell checked, every problem reported (not just the first)."""
    issues: list[Issue] = []

    def problem(column: str, message: str) -> None:
        issues.append(Issue(line, column, message))

    for column, value in cells.items():  # identifying data, in any cell
        for pattern, what in LOOKS_LIKE:
            if value and pattern.search(value):
                problem(column, f"Looks like {what}. Remove it: the app needs no identifying information")
                break
    if issues:
        return None, issues  # don't echo or check further a row that may hold identifying data

    def required(column: str) -> str | None:
        value = cells.get(column, "").strip()
        if not value:
            problem(column, "Required")
            return None
        return value

    out: dict = {}
    if (v := required("case_type")) is not None:
        out["case_type"] = CASE_TYPES.get(v.lower().replace("_", " ").strip()) or CASE_TYPES.get(v.lower())
        if out["case_type"] is None:
            problem("case_type", f"Unknown case type '{v}'. Use pi, class_action or mass_tort")
    if (v := required("stage")) is not None:
        key = v.lower().strip()
        out["stage"] = stage_names.get(key) or STAGES.get(key) or STAGES.get(key.replace("_", " "))
        if out["stage"] is None:
            problem("stage", f"Unknown stage '{v}'. Use filed, discovery or settlement_talks, or map your stage name "
                             "to one of them")
    if (v := required("filed_date")) is not None:
        try:
            out["filed_date"] = _date(v)
            if out["filed_date"] > today:
                problem("filed_date", "Can't be in the future")
        except ValueError as exc:
            problem("filed_date", str(exc))
    if (v := required("projected_fee")) is not None:
        try:
            out["projected_fee"] = _money(v)
        except ValueError as exc:
            problem("projected_fee", str(exc))
    if (v := required("jurisdiction")) is not None:
        out["jurisdiction"] = v.upper()
        if out["jurisdiction"] not in STATES:
            problem("jurisdiction", f"'{v}' isn't a US state code. Use two letters, like NY")
    if v := cells.get("reference", "").strip():
        if REFERENCE.match(v):
            out["reference"] = v
        else:
            problem("reference", "Use your own short code (letters, digits, . _ -), at most 40 characters")
    if v := cells.get("mdl_docket", "").strip():
        if MDL.match(v):
            out["mdl_docket"] = v
        else:
            problem("mdl_docket", "Use the MDL's number, like 2738")
    if v := cells.get("fee_share", "").strip():
        try:
            out["fee_share"] = _share(v)
        except ValueError as exc:
            problem("fee_share", str(exc))
    if v := cells.get("stage_date", "").strip():
        try:
            out["stage_date"] = _date(v)
            if out["stage_date"] > today:
                problem("stage_date", "Can't be in the future")
            elif isinstance(out.get("filed_date"), date) and out["stage_date"] < out["filed_date"]:
                problem("stage_date", "Can't be before the filing date")
        except ValueError as exc:
            problem("stage_date", str(exc))
    if out.get("mdl_docket") and out.get("case_type") not in (None, "mass_tort"):
        problem("mdl_docket", "Only a mass tort can belong to an MDL")
    if issues:
        return None, issues
    return ImportRow(line=line, **out), []


def stale_warnings(row: ImportRow, today: date) -> list[Issue]:
    out = []
    years_filed = (today - row.filed_date).days / 365.25
    if row.stage == "filed" and years_filed >= STALE_FILED_YEARS:
        out.append(Issue(row.line, "stage", f"Still at 'filed' {years_filed:.1f} years after filing: is the stage "
                                            "up to date?"))
    if row.stage_date and (today - row.stage_date).days / 365.25 >= STALE_STAGE_YEARS:
        years = (today - row.stage_date).days / 365.25
        out.append(Issue(row.line, "stage_date", f"In the same stage for {years:.1f} years: is it up to date?"))
    return out


def check_csv(text: str | bytes, *, today: date | None = None, stage_names: dict[str, str] | None = None,
              existing_references: set[str] | None = None) -> ImportReport:
    """The whole file. stage_names maps the firm's own stage words to filed, discovery or settlement_talks;
    existing_references are the references the firm already has (a repeat is an error)."""
    today = today or date.today()
    report = ImportReport()
    raw = text.encode() if isinstance(text, str) else text
    if len(raw) > MAX_BYTES:
        report.errors.append(Issue(0, None, f"The file is larger than {MAX_BYTES // 1_000_000} MB; split it"))
        return report
    try:
        decoded = raw.decode("utf-8-sig")  # Excel adds a byte-order mark; utf-8-sig drops it
    except UnicodeDecodeError:
        report.errors.append(Issue(0, None, "The file isn't UTF-8 text. In Excel, save as 'CSV UTF-8'"))
        return report
    names = {k.strip().lower(): v for k, v in (stage_names or {}).items()}
    bad_targets = sorted(set(names.values()) - set(STAGES.values()))
    if bad_targets:
        report.errors.append(Issue(0, None, f"Stage names can only map to filed, discovery or settlement_talks, "
                                            f"not {', '.join(bad_targets)}"))
        return report

    reader = csv.reader(io.StringIO(decoded))
    try:
        headers = next(reader)
    except (StopIteration, csv.Error):
        report.errors.append(Issue(0, None, "The file is empty"))
        return report
    report.columns, column_issues = read_columns(headers)
    if column_issues:
        report.errors.extend(column_issues)
        return report  # fix the columns first; checking rows against the wrong columns would mislead

    seen_refs: dict[str, int] = {}
    seen_details: dict[tuple, int] = {}
    existing = {r.lower() for r in (existing_references or set())}
    count = 0
    try:
        for line, values in enumerate(reader, start=2):
            if not any(v.strip() for v in values):
                continue  # blank lines are fine
            count += 1
            if count > MAX_ROWS:
                report.errors.append(Issue(line, None, f"More than {MAX_ROWS:,} cases; split the file"))
                break
            if len(values) != len(headers):
                report.errors.append(Issue(line, None, f"Has {len(values)} values but there are {len(headers)} "
                                                       "columns"))
                continue
            cells = {report.columns[h]: v for h, v in zip(headers, values)}
            row, issues = check_row(line, cells, today=today, stage_names=names)
            report.errors.extend(issues)
            if row is None:
                continue
            if row.reference:
                key = row.reference.lower()
                if key in seen_refs:
                    report.errors.append(Issue(line, "reference", f"Reference {row.reference} is also on line "
                                                                  f"{seen_refs[key]}"))
                    continue
                if key in existing:
                    report.errors.append(Issue(line, "reference", f"The firm already has a case {row.reference}"))
                    continue
                seen_refs[key] = line
            details = (row.case_type, row.stage, row.filed_date, row.projected_fee, row.jurisdiction, row.mdl_docket)
            if details in seen_details:
                report.warnings.append(Issue(line, None, f"Same details as line {seen_details[details]}: a "
                                                         "duplicate?"))
            else:
                seen_details[details] = line
            report.warnings.extend(stale_warnings(row, today))
            report.rows.append(row)
    except csv.Error as exc:
        report.errors.append(Issue(reader.line_num, None, f"The file can't be read as CSV ({exc})"))
    if count == 0 and report.ok:
        report.errors.append(Issue(0, None, "The file has a header but no cases"))
    return report
