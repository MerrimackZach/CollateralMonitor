"""Draw the one-page collateral summary PDF from gathered report data.

This file only lays out numbers that app/report.py already gathered from the
API. It decides words, fonts and positions, never financial results.
"""
from __future__ import annotations

from decimal import Decimal
from io import BytesIO
from typing import TYPE_CHECKING
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

if TYPE_CHECKING:  # only for type hints, so this file never imports the web layer
    from app.report import ReportData
    from app.schemas import ProbabilityIntervalOut

TOP_ROWS = 5  # jurisdictions and largest cases shown

# --- colors and text styles ---

LEVEL_LABEL = {"ok": "OK", "watch": "Watch", "breach": "Breach"}
LEVEL_FILL = {
    "ok": colors.HexColor("#E6F4EA"),
    "watch": colors.HexColor("#FEF3D6"),
    "breach": colors.HexColor("#FCE4E2"),
}
HEADLINE = {
    "ok": "All covenants are met",
    "watch": "Covenants are met, with warning signs",
    "breach": "Action needed: a lending test is failing",
}
CHECK_NAME = {
    "coverage": "Coverage covenant",
    "cushion": "Cushion before a breach",
    "borrowing_base": "Borrowing base",
    "simulated_breach": "Simulated breach risk",
}
GRID = colors.HexColor("#C8CDD2")
HEADER_FILL = colors.HexColor("#F1F3F5")
OVER_TEXT = colors.HexColor("#B3261E")

_base = getSampleStyleSheet()
TITLE = ParagraphStyle("title", parent=_base["Title"], fontSize=16, spaceAfter=2, alignment=0)
SUBTITLE = ParagraphStyle("subtitle", parent=_base["Normal"], fontSize=9, textColor=colors.grey)
SECTION = ParagraphStyle(
    "section", parent=_base["Heading2"], fontSize=11, spaceBefore=6, spaceAfter=3
)
BODY = ParagraphStyle("body", parent=_base["Normal"], fontSize=8.5, leading=11)
SMALL = ParagraphStyle(
    "small", parent=BODY, fontSize=7.5, leading=9.5, textColor=colors.grey, spaceBefore=2
)
CELL = ParagraphStyle("cell", parent=BODY, fontSize=8, leading=10)


# --- number formats (display only) ---

def money(value: Decimal | float | str) -> str:
    return f"${Decimal(str(value)):,.0f}"


def millions(value: Decimal | float | str) -> str:
    return f"${Decimal(str(value)) / 1_000_000:,.2f}M"


def pct(fraction: float) -> str:
    return f"{fraction * 100:.1f}%"


# Rounding can leave the lower end of a zero-count range as a speck like 1e-17
# instead of exactly 0. One hit in 200,000 futures still gives about 1e-6.
ZERO = 1e-9


def pct_range(interval: ProbabilityIntervalOut) -> str:
    """The API's 95% range as text: "5.8% to 6.8%", or "under 0.4%" for a zero count."""
    if interval.low < ZERO:
        return "under 0.1%" if interval.high < 0.001 else f"under {pct(interval.high)}"
    return f"{pct(interval.low)} to {pct(interval.high)}"


def pct_with_range(probability: float, interval: ProbabilityIntervalOut | None) -> str:
    """A table cell: "6.5% (5.8% to 6.8%)", or just "6.5%" when there is no range."""
    if interval is None:
        return pct(probability)
    return f"{pct(probability)} ({pct_range(interval)})"


def ratio(value: Decimal | str | None) -> str:
    return "n/a" if value is None else f"{Decimal(str(value)):.2f}x"


def label(name: str) -> str:
    """class_action -> Class action, pi -> PI."""
    if name == "pi":
        return "PI"
    text = name.replace("_", " ")
    return text[:1].upper() + text[1:]


# --- building blocks ---

def _table(rows: list[list], widths: list[float], numeric_from: int = 1) -> Table:
    """A table with a shaded header row and right-aligned number columns."""
    table = Table(rows, colWidths=widths, hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("FONT", (0, 0), (-1, -1), "Helvetica", 8),
                ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8),
                ("BACKGROUND", (0, 0), (-1, 0), HEADER_FILL),
                ("LINEBELOW", (0, 0), (-1, -1), 0.4, GRID),
                ("ALIGN", (numeric_from, 0), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ]
        )
    )
    return table


def _mark_over(table: Table, rows: list[bool], column: int) -> None:
    """Color a share red when it is over its cap. rows excludes the header."""
    for i, over in enumerate(rows, start=1):
        if over:
            table.setStyle(
                [
                    ("TEXTCOLOR", (column, i), (column, i), OVER_TEXT),
                    ("FONT", (column, i), (column, i), "Helvetica-Bold", 8),
                ]
            )


def _check_detail(key: str, level: str, report: ReportData) -> str:
    """One sentence per covenant check, built from the API's numbers."""
    c = report.covenant
    if key == "coverage":
        if c.coverage_ratio is None:
            return "Nothing is outstanding, so there is nothing to test."
        return f"{ratio(c.coverage_ratio)} against a {ratio(c.min_coverage_ratio)} minimum."
    if key == "cushion" and c.cushion is not None:
        amount = Decimal(str(c.cushion.amount))
        if amount >= 0:
            return (
                f"Counted collateral could fall by {money(amount)} "
                f"({pct(c.cushion.share)}) before the covenant is breached."
            )
        return f"Counted collateral is {money(-amount)} short of the covenant line."
    if key == "borrowing_base":
        if level == "breach":
            return (
                f"The balance of {money(c.outstanding)} is "
                f"{money(c.borrowing_base_deficiency)} over the "
                f"{money(c.borrowing_base)} borrowing base."
            )
        return (
            f"The balance of {money(c.outstanding)} is within the "
            f"{money(c.borrowing_base)} borrowing base; "
            f"{money(c.available_credit)} of credit is still available."
        )
    if key == "simulated_breach" and c.simulation is not None:
        sim = c.simulation
        text = (
            f"{pct(sim.exact_breach_probability)} of {sim.n_scenarios:,} simulated "
            "futures (moderate correlation) end below the covenant line after the caps"
        )
        if sim.exact_breach_interval is not None:
            text += f" (95% range {pct_range(sim.exact_breach_interval)})"
        text += f"; {pct(sim.breach_probability)} before caps."
        threshold = c.thresholds.watch_breach_probability
        interval = sim.exact_breach_interval
        if interval and sim.exact_breach_probability < threshold <= interval.high:
            text += f" The range reaches {pct(threshold)}, so that risk can't be ruled out."
        return text
    return ""


# --- sections ---

def _header(report: ReportData) -> list:
    return [
        Paragraph(
            f"Collateral Summary: {escape(report.firm_name)} ({escape(report.firm_state)})",
            TITLE,
        ),
        Paragraph(
            f"As of {report.as_of:%B} {report.as_of.day}, {report.as_of.year}. "
            "Synthetic data for a portfolio "
            "project; illustrative only, not investment advice.",
            SUBTITLE,
        ),
    ]


def _covenant_section(report: ReportData) -> list:
    c = report.covenant
    banner = Table(
        [[f"{LEVEL_LABEL[c.level].upper()}: {HEADLINE[c.level]}"]],
        colWidths=[7.3 * inch],
        hAlign="LEFT",
    )
    banner.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), LEVEL_FILL[c.level]),
                ("FONT", (0, 0), (-1, -1), "Helvetica-Bold", 9.5),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )

    rows = [["Check", "Status", "Detail"]]
    for check in c.checks:
        rows.append(
            [
                CHECK_NAME[check.key],
                LEVEL_LABEL[check.level],
                Paragraph(_check_detail(check.key, check.level, report), CELL),
            ]
        )
    checks = _table(rows, [1.5 * inch, 0.6 * inch, 5.2 * inch], numeric_from=99)
    for i, check in enumerate(c.checks, start=1):
        checks.setStyle([("BACKGROUND", (1, i), (1, i), LEVEL_FILL[check.level])])

    return [
        Paragraph("Covenant status", SECTION),
        banner,
        Spacer(1, 4),
        checks,
        Paragraph(
            f"Warnings are monitoring choices, not lender rules: below "
            f"{pct(c.thresholds.watch_cushion_share)} cushion, or at "
            f"{pct(c.thresholds.watch_breach_probability)} at the top of the simulated "
            "breach risk's 95% range.",
            SMALL,
        ),
    ]


def _key_figures(report: ReportData) -> list:
    b = report.borrowing
    v = report.valuation
    rows = [
        ["Present value", money(b.total_present_value), "Commitment", money(b.commitment)],
        ["Counted value (after caps)", money(b.counted_value), "Outstanding balance", money(b.outstanding)],
        ["Excluded by caps", money(b.excluded_value), "Available credit", money(b.available_credit)],
        ["Borrowing base", money(b.borrowing_base), "Coverage ratio", f"{ratio(b.coverage_ratio)} (min {ratio(b.min_coverage_ratio)})"],
    ]
    table = Table(rows, colWidths=[1.75 * inch, 1.3 * inch, 1.75 * inch, 2.5 * inch], hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("FONT", (0, 0), (-1, -1), "Helvetica", 8),
                ("FONT", (1, 0), (1, -1), "Helvetica-Bold", 8),
                ("FONT", (3, 0), (3, -1), "Helvetica-Bold", 8),
                ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                ("LINEBELOW", (0, 0), (-1, -1), 0.4, GRID),
                ("LEFTPADDING", (2, 0), (2, -1), 18),
                ("TOPPADDING", (0, 0), (-1, -1), 2.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
            ]
        )
    )
    return [
        Paragraph("Valuation and borrowing base", SECTION),
        table,
        Paragraph(
            f"{v.case_count} cases. Projected fees {money(v.total_projected_fee)}, "
            f"expected fees {money(v.total_expected_fee)} after win probabilities, "
            f"present value {money(v.total_present_value)} after discounting at "
            f"{pct(float(v.discount_rate))} a year.",
            SMALL,
        ),
    ]


def _share_table(groups, name_header: str, limit: int | None = None):
    shown = groups[:limit] if limit else groups
    rows = [[name_header, "Cases", "Present value", "Share", "Cap"]]
    for g in shown:
        rows.append(
            [
                label(g.name) if name_header == "Case type" else g.name,
                str(g.case_count),
                money(g.present_value),
                pct(g.share) + (" over" if g.over_cap else ""),
                "none" if g.cap is None else pct(g.cap),
            ]
        )
    table = _table(rows, [0.9 * inch, 0.45 * inch, 1.0 * inch, 0.75 * inch, 0.45 * inch])
    _mark_over(table, [g.over_cap for g in shown], column=3)
    return table


def _composition(report: ReportData) -> list:
    conc = report.concentration
    if not conc.top_cases:
        return [Paragraph("Composition and concentration", SECTION), Paragraph("No cases.", BODY)]

    side_by_side = Table(
        [[
            _share_table(conc.by_case_type, "Case type"),
            _share_table(conc.by_jurisdiction, "Jurisdiction", limit=TOP_ROWS),
        ]],
        colWidths=[3.65 * inch, 3.65 * inch],
        hAlign="LEFT",
    )
    side_by_side.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )

    rows = [["#", "Type", "Stage", "State", "Present value", "Share"]]
    for case in conc.top_cases[:TOP_ROWS]:
        rows.append(
            [
                str(case.rank),
                label(case.case_type),
                label(case.stage),
                case.jurisdiction,
                money(case.present_value),
                pct(case.share) + (" over" if case.over_cap else ""),
            ]
        )
    largest = _table(
        rows,
        [0.3 * inch, 1.0 * inch, 1.2 * inch, 0.5 * inch, 1.1 * inch, 0.9 * inch],
        numeric_from=4,
    )
    _mark_over(largest, [c.over_cap for c in conc.top_cases[:TOP_ROWS]], column=5)

    single = conc.limits.single_case if conc.limits else None
    caps_note = (
        "This firm has no credit facility, so no caps apply."
        if conc.limits is None
        else "Shares are of total present value; \"over\" marks a share above its cap"
        + (f" (single case {pct(single)})." if single is not None else ".")
        + f" The {TOP_ROWS} largest jurisdictions are shown. The tables overlap, so"
        " shares from different tables do not add up."
    )
    return [
        Paragraph("Composition and concentration", SECTION),
        side_by_side,
        Spacer(1, 6),
        Paragraph(f"Largest cases (top {TOP_ROWS})", BODY),
        Spacer(1, 2),
        largest,
        Paragraph(caps_note, SMALL),
    ]


def _risk(report: ReportData) -> list:
    rows = [
        [
            "Correlation",
            "P10",
            "P50",
            "P90",
            "Below loan",
            "Below covenant line",
            "Before caps",
        ]
    ]
    for row in report.simulations:
        r = row.run
        has_loan = r.outstanding_balance > 0
        rows.append(
            [
                row.setting,
                millions(r.p10),
                millions(r.p50),
                millions(r.p90),
                (
                    pct_with_range(r.shortfall_probability, r.shortfall_interval)
                    if has_loan
                    else "no loan"
                ),
                (
                    pct_with_range(r.exact_breach_probability, r.exact_breach_interval)
                    if has_loan
                    else "no loan"
                ),
                pct(r.covenant_breach_probability) if has_loan else "",
            ]
        )
    first = report.simulations[0].run
    # The probability columns are wide enough for a range on the same line;
    # a second line per row would push the page past one sheet.
    widths = [0.9, 0.75, 0.75, 0.75, 1.45, 1.6, 0.9]
    return [
        Paragraph("Simulated risk", SECTION),
        _table(rows, [w * inch for w in widths]),
        Paragraph(
            f"{first.n_scenarios:,} simulated futures per setting (seed {first.seed}); "
            f"brackets show the 95% range for sampling noise. \"Below covenant line\" "
            f"counts collateral after the concentration caps, as the loan does; "
            f"\"Before caps\" compares raw value with the line. "
            f"P10 is a bad-but-plausible outcome (1 in 10 futures end lower); P90 a good one. "
            f"Loan balance {money(first.outstanding_balance)}; covenant line "
            f"{money(first.covenant_line)}.",
            SMALL,
        ),
    ]


def _notes() -> list:
    return [
        Paragraph("Notes", SECTION),
        Paragraph(
            "Every figure comes from the CollateralMonitor API. The 12% discount rate, "
            "win probabilities and durations are placeholders, not measured values. "
            "Correlation settings are assumptions. Simulated covenant breach applies "
            "eligibility and the concentration caps inside every simulated future, each "
            "measured against that future's own total. The ranges cover sampling noise "
            "only, not wrong assumptions.",
            SMALL,
        ),
    ]


def _footer(assumptions: str):
    """Draws the footer on each page: the app on the left, the assumption version on the right.

    It sits in the bottom margin, so the version never pushes the summary onto a second page.
    """

    def draw(canvas, doc) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.grey)
        left = "CollateralMonitor: litigation portfolio collateral monitor. Synthetic data."
        canvas.drawString(doc.leftMargin, 0.4 * inch, left)
        # Beside it if both fit (with a gap), otherwise one line higher: a long name never overlaps.
        room = doc.width - stringWidth(left, "Helvetica", 7) - 0.3 * inch
        y = 0.4 * inch if stringWidth(assumptions, "Helvetica", 7) <= room else 0.4 * inch + 9
        canvas.drawRightString(doc.pagesize[0] - doc.rightMargin, y, assumptions)
        canvas.restoreState()

    return draw


def render_pdf(report: ReportData) -> bytes:
    """Lay out the report on a US Letter page and return the PDF file's bytes."""
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        leftMargin=0.6 * inch,
        rightMargin=0.6 * inch,
        topMargin=0.5 * inch,
        bottomMargin=0.6 * inch,
        title=f"Collateral Summary: {report.firm_name}",
        author="CollateralMonitor",
    )
    story = [
        *_header(report),
        *_covenant_section(report),
        *_key_figures(report),
        *_composition(report),
        *_risk(report),
        *_notes(),
    ]
    footer = _footer(report.assumptions)
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()
