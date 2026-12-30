"""The model study as a PDF: what drives a portfolio's risk, and what happens if the assumptions are wrong.

    python -m app.model_study_pdf                         # writes ../docs/model_study_report.pdf
    python -m app.model_study_pdf --write other/path.pdf

Covers docs/assumption_ranges.md and docs/firm_study.md. Numbers and sentences come from
app/model_study_content.py; this file draws the charts and lays out the pages. The 300-firm study is read
from its saved files; the demo firms' assumption-range runs need the seeded database.
"""
from __future__ import annotations

import argparse
from datetime import date
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.graphics.shapes import Circle, Drawing, Line, Polygon, Rect
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.platypus import (
    CondPageBreak,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.model_study_content import (
    CAVEATS,
    FEATURE_LABEL,
    GLOSSARY,
    DemoRanges,
    RunFigures,
    Study,
    expectations,
    findings,
    groups,
    pct,
    summary_cards,
)
from app.public_data_charts import GREY, INK, LIGHT, _key, _text
from app.public_data_pdf import (
    BULLET,
    CAPTION,
    CARD_FILL,
    CARD_Q,
    CARD_TEXT,
    NOTE_FILL,
    NOTE_HEAD,
    WIDTH,
    _box,
)
from app.report_pdf import BODY, CELL, SECTION, SUBTITLE, TITLE, _table, money

POINT = colors.HexColor("#8A8F94")  # table values
RANGES = colors.HexColor("#1F4E79")  # with assumption ranges
OWN = colors.HexColor("#A9C4DE")  # each case its own range
RAISES = colors.HexColor("#B3261E")
LOWERS = colors.HexColor("#1E7B34")
SIZE_COLORS = [("20 to 49 cases", colors.HexColor("#C0504D")), ("50 to 149", colors.HexColor("#E3A33B")),
               ("150 or more", colors.HexColor("#1F4E79"))]


def _p(text: str, style=BODY) -> Paragraph:
    return Paragraph(escape(text), style)


def _bullets(items: list[str]) -> list:
    return [Paragraph(f"&bull; {escape(t)}", BULLET) for t in items]


def _meaning(text: str) -> Table:
    return _box([_p("What this means for a lender", NOTE_HEAD), _p(text)], NOTE_FILL)


def _section(title: str, intro: str) -> list:
    return [CondPageBreak(2.2 * inch), Paragraph(title, SECTION), _p(intro), Spacer(1, 4)]


def _cards(cards) -> Table:
    """The four question cards, two by two."""
    cells = [[_p(c.question, CARD_Q), _p(c.answer, CARD_TEXT),
              Paragraph(f"<b>For a lender:</b> {escape(c.meaning)}", CARD_TEXT)] for c in cards]
    cells += [[]] * (len(cells) % 2)
    table = Table([cells[i:i + 2] for i in range(0, len(cells), 2)], colWidths=[WIDTH / 2] * 2)
    table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BACKGROUND", (0, 0), (-1, -1), CARD_FILL),
                               ("LINEAFTER", (0, 0), (0, -1), 4, colors.white),
                               ("LINEBELOW", (0, 0), (-1, -2), 4, colors.white),
                               ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                               ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    return table


# ---------- charts (they draw numbers they are given; they compute nothing) ----------

def _axis(d: Drawing, x, base, top, ticks, fmt) -> None:
    for t in ticks:
        d.add(Line(x(t), base, x(t), top, strokeColor=LIGHT, strokeWidth=0.5))
        _text(d, x(t), base - 9, fmt(t), 6.5, "middle", GREY)


def demo_dumbbell(demo: list[DemoRanges], width: float) -> Drawing:
    """Each demo firm's breach chance: table values, with ranges, and each case its own range."""
    left, right, row_h = 110, 20, 24
    plot_w = width - left - right
    height = 48 + row_h * len(demo)
    d = Drawing(width, height)
    _text(d, 0, height - 10, "Breach chance by demo firm", 8, bold=True)
    _key(d, left, height - 24, [(POINT, "Table values", "dot"), (RANGES, "With ranges", "diamond"),
                                (OWN, "Each case its own range", "dot")])
    x = lambda v: left + v * plot_w  # noqa: E731
    base, top = 18, 18 + row_h * len(demo)
    _axis(d, x, base, top, [0, 0.25, 0.5, 0.75, 1.0], lambda t: f"{t:.0%}")
    d.add(Line(x(0.05), base, x(0.05), top, strokeColor=RAISES, strokeWidth=0.6, strokeDashArray=[2, 2]))
    _text(d, x(0.05) + 3, base + 2, "5% warning", 6, color=RAISES)
    for i, f in enumerate(demo):
        y = top - row_h * i - row_h / 2
        _text(d, 0, y - 2.5, f.name.replace("Demo Firm ", ""), 7.5, bold=True)
        d.add(Line(x(f.point.breach), y, x(f.ranges.breach), y, strokeColor=INK, strokeWidth=0.8))
        d.add(Circle(x(f.own.breach), y, 3, fillColor=OWN, strokeColor=None))
        d.add(Circle(x(f.point.breach), y, 3.2, fillColor=POINT, strokeColor=None))
        xr = x(f.ranges.breach)
        d.add(Polygon([xr, y - 3.8, xr + 3.8, y, xr, y + 3.8, xr - 3.8, y], fillColor=RANGES, strokeColor=None))
    return d


def coefficients(effects, width: float, title: str, scale: float = 100, unit: str = " pts") -> Drawing:
    """Standardized coefficients with their 95% ranges: red raises, green lowers, grey not clear."""
    left, right, row_h = 150, 46, 14
    plot_w = width - left - right
    lo = min(min(e.coefficient_low for e in effects), 0)
    hi = max(max(e.coefficient_high for e in effects), 0)
    pad = (hi - lo) * 0.05 or 1
    lo, hi = lo - pad, hi + pad
    x = lambda v: left + (v - lo) / (hi - lo) * plot_w  # noqa: E731
    height = 42 + row_h * len(effects)
    d = Drawing(width, height)
    _text(d, 0, height - 10, title, 8, bold=True)
    base, top = 18, 18 + row_h * len(effects)
    step = _nice((hi - lo) / 4)
    t = step * round(lo / step)
    ticks = []
    while t <= hi:
        if t >= lo:
            ticks.append(t)
        t += step
    _axis(d, x, base, top, ticks, lambda v: "0" if abs(v * scale) < 1e-9 else f"{v * scale:+.0f}")
    d.add(Line(x(0), base, x(0), top, strokeColor=INK, strokeWidth=0.8))
    for i, e in enumerate(effects):
        y = top - row_h * i - row_h / 2
        color = (RAISES if e.coefficient > 0 else LOWERS) if e.drives else GREY
        _text(d, 0, y - 2.5, FEATURE_LABEL[e.feature], 7)
        d.add(Line(x(e.coefficient_low), y, x(e.coefficient_high), y, strokeColor=color, strokeWidth=1.2))
        d.add(Rect(x(e.coefficient) - 2.5, y - 2.5, 5, 5, fillColor=color, strokeColor=None))
        _text(d, left + plot_w + 6, y - 2.5, f"{e.coefficient * scale:+.1f}{unit}", 7)
    return d


def _nice(step: float) -> float:
    """A round step near the one given: 1, 2 or 5 times a power of ten."""
    import math
    power = 10 ** math.floor(math.log10(step)) if step > 0 else 1
    return min((m * power for m in (1, 2, 5, 10)), key=lambda s: abs(s - step))


def scatter_largest_case(study: Study, width: float) -> Drawing:
    """Each firm: its largest case's share against its breach chance, colored by size."""
    left, bottom, height = 34, 22, 190
    plot_w, plot_h = width - left - 10, height - bottom - 34
    d = Drawing(width, height)
    _text(d, 0, height - 10, "Breach chance against the largest case's share of value (one dot per firm)", 8,
          bold=True)
    _key(d, left, height - 22, [(c, label, "dot") for label, c in SIZE_COLORS])
    x = lambda v: left + min(v, 1.0) * plot_w  # noqa: E731
    top_b = max(0.7, max(r.breach for r in study.firms))
    y = lambda v: bottom + v / top_b * plot_h  # noqa: E731
    for t in (0, 0.25, 0.5, 0.75, 1.0):
        d.add(Line(x(t), bottom, x(t), bottom + plot_h, strokeColor=LIGHT, strokeWidth=0.5))
        _text(d, x(t), bottom - 9, f"{t:.0%}", 6.5, "middle", GREY)
    for t in (0, 0.2, 0.4, 0.6):
        d.add(Line(left, y(t), left + plot_w, y(t), strokeColor=LIGHT, strokeWidth=0.5))
        _text(d, left - 3, y(t) - 2, f"{t:.0%}", 6.5, "end", GREY)
    d.add(Line(left, y(0.05), left + plot_w, y(0.05), strokeColor=RAISES, strokeWidth=0.6, strokeDashArray=[2, 2]))
    for r in study.firms:
        color = SIZE_COLORS[0][1] if r.n_cases < 50 else SIZE_COLORS[1][1] if r.n_cases < 150 else SIZE_COLORS[2][1]
        d.add(Circle(x(r.largest_case_share), y(r.breach), 1.8, fillColor=color, strokeColor=None,
                     fillOpacity=0.75))
    return d


def scatter_ranges(study: Study, width: float) -> Drawing:
    """Each firm: breach chance with table values against with ranges. Above the line means ranges raise it."""
    size = min(width, 230)
    left, bottom = 34, 22
    plot = size - left - 10
    d = Drawing(width, size + 20)
    _text(d, 0, size + 10, "Breach chance: table values (across) against with ranges (up)", 8, bold=True)
    top = max(0.7, max(max(r.breach, r.breach_ranges) for r in study.firms))
    s = lambda v: v / top * plot  # noqa: E731
    for t in (0, 0.25, 0.5):
        d.add(Line(left + s(t), bottom, left + s(t), bottom + plot, strokeColor=LIGHT, strokeWidth=0.5))
        d.add(Line(left, bottom + s(t), left + plot, bottom + s(t), strokeColor=LIGHT, strokeWidth=0.5))
        _text(d, left + s(t), bottom - 9, f"{t:.0%}", 6.5, "middle", GREY)
        _text(d, left - 3, bottom + s(t) - 2, f"{t:.0%}", 6.5, "end", GREY)
    d.add(Line(left, bottom, left + plot, bottom + plot, strokeColor=INK, strokeWidth=0.6, strokeDashArray=[3, 2]))
    for r in study.firms:
        color = RAISES if r.breach_ranges > r.breach else LOWERS if r.breach_ranges < r.breach else GREY
        d.add(Circle(left + s(r.breach), bottom + s(r.breach_ranges), 1.8, fillColor=color, strokeColor=None,
                     fillOpacity=0.75))
    _text(d, left + plot + 14, bottom + plot * 0.75, "red: ranges raise it", 7, color=RAISES)
    _text(d, left + plot + 14, bottom + plot * 0.75 - 11, "green: ranges lower it", 7, color=LOWERS)
    _text(d, left + plot + 14, bottom + plot * 0.75 - 22, "dashed: no change", 7, color=INK)
    return d


# ---------- sections ----------

def _run_row(label: str, f: RunFigures) -> list:
    return [label, money(f.mean), money(f.p10), money(f.p90), pct(f.shortfall),
            f"{pct(f.breach)} ({pct(f.breach_low)} to {pct(f.breach_high)})"]


def _ranges_section(demo: list[DemoRanges], version: int | None) -> list:
    rows = [["Firm and run", "Mean", "P10", "P90", "Shortfall", "Breach chance (95% range)"]]
    for f in demo:
        rows.append([Paragraph(f"<b>{escape(f.name)}</b> (loan {money(f.loan)})", CELL), "", "", "", "", ""])
        rows += [_run_row("   Table values", f.point), _run_row("   With ranges", f.ranges),
                 _run_row("   Each case its own range", f.own)]
    sens = [["Firm", "Kappa 5", "Kappa 10", "Kappa 30", "Sigma 0.25"]]
    for f in demo:
        sens.append([f.name, pct(f.kappa_5.breach), pct(f.ranges.breach), pct(f.kappa_30.breach),
                     pct(f.sigma_quarter.breach)])
    which = f"assumption version {version}" if version is not None else "the assumption version in force"
    return [
        *_section("1. What if the assumptions are wrong?",
                  "Every simulated future usually uses the assumption table's win chances and durations exactly. "
                  "With assumption ranges, each future first draws its own win chance for every case type and "
                  "stage (a Beta distribution around the table value, as if it rested on 10 cases of evidence) and "
                  "a duration multiplier (sigma 0.5), shared by every case in that cell. Each case's own luck is "
                  f"unchanged. Demo firms under {which}, 10,000 futures."),
        demo_dumbbell(demo, WIDTH), Spacer(1, 4),
        _table(rows, [WIDTH * 0.27, WIDTH * 0.13, WIDTH * 0.13, WIDTH * 0.13, WIDTH * 0.1, WIDTH * 0.24]),
        Spacer(1, 4),
        _p("How much the answer depends on the settings (breach chance):", CAPTION),
        _table(sens, [WIDTH * 0.32] + [WIDTH * 0.17] * 4),
        Spacer(1, 6),
        _meaning("Not knowing the true assumptions is a risk on top of each case's luck, but only when one error "
                 "hits many cases at once: errors drawn case by case cancel out. Uncertainty pushes outcomes to "
                 "the extremes, so a firm that is likely to breach becomes less certain to, and one that is "
                 "unlikely becomes more likely. The timing range matters far more than the win-chance range."),
    ]


def _study_section(study: Study) -> list:
    f = study.firms
    group_rows = [["Group", "Firms", "Alert would warn", "Median breach chance"]]
    for name, gs in groups(study):
        for g in gs:
            group_rows.append([f"{name}: {g.label}", str(g.firms), pct(g.watch_share, 0), pct(g.median_breach)])
    effect_rows = [["Feature", "Alone (Spearman)", "Holding others fixed", "Verdict"]]
    for e in study.for_result("breach"):
        effect_rows.append([FEATURE_LABEL[e.feature], f"{e.spearman:+.2f} ({e.spearman_low:+.2f} to "
                            f"{e.spearman_high:+.2f})", f"{e.coefficient * 100:+.1f} pts ({e.coefficient_low * 100:+.1f}"
                            f" to {e.coefficient_high * 100:+.1f})", e.verdict])
    exp_rows = [["Written down before the study", "Result", "Held?"]]
    for text, verdict, held in expectations(study):
        exp_rows.append([text, verdict, "yes" if held else "no"])
    return [
        *_section("2. What drives a portfolio's risk?",
                  f"{len(f)} synthetic firms built by the demo generator, varying in size, case mix, home-state "
                  "concentration, loan maturity and utilization, each with a loan sized on its own borrowing base "
                  "and 10,000 simulated futures. Every feature is then compared with every result, alone and "
                  "holding the others fixed."),
        _table(group_rows, [WIDTH * 0.46, WIDTH * 0.12, WIDTH * 0.2, WIDTH * 0.22]),
        Spacer(1, 6),
        scatter_largest_case(study, WIDTH),
        _p("Dashed red line: the 5% warning level. Small firms (red) with one dominant case sit at the top right.",
           CAPTION),
        CondPageBreak(3 * inch),
        coefficients(study.for_result("breach"), WIDTH,
                     "Breach chance: change for a one-standard-deviation change in each feature, others held fixed"),
        _p("Red: raises breach risk; green: lowers it; grey: its 95% range includes zero.", CAPTION),
        _table(effect_rows, [WIDTH * 0.27, WIDTH * 0.24, WIDTH * 0.27, WIDTH * 0.22]),
        Spacer(1, 6),
        _meaning("Lumpiness is the risk: small portfolios and ones a single case dominates are where the warnings "
                 "are, and class actions matter because they are the largest single fees. Slow portfolios are "
                 "riskier. Risks the lending rules count when the loan is sized (maturity, state concentration) "
                 "become a smaller loan instead of a higher breach chance."),
        KeepTogether([Paragraph("The plan's expectations, checked", SECTION),
                      _table(exp_rows, [WIDTH * 0.55, WIDTH * 0.3, WIDTH * 0.15])]),
        CondPageBreak(3.5 * inch),
        Paragraph("3. Assumption ranges across 300 firms", SECTION),
        scatter_ranges(study, WIDTH),
        _p(f"{study.ranges.raised} of {len(f)} firms' breach chances rise with ranges; "
           f"{_of(study.ranges.lowered_above_half, study.ranges.above_half)} firms starting at 50% or more fall. "
           f"{study.ranges.watch_ranges_crossing} firms cross the 5% warning line.", CAPTION),
    ]


def _of(part: int, whole: int) -> str:
    """ "all 7 of the 7" reads badly: "all 7", or "5 of the 7"."""
    return f"all {whole}" if part == whole else f"{part} of the {whole}"


def render_model_study_pdf(study: Study, demo: list[DemoRanges], version: int | None = None,
                           as_of: date | None = None) -> bytes:
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter, leftMargin=0.6 * inch, rightMargin=0.6 * inch,
                            topMargin=0.5 * inch, bottomMargin=0.6 * inch,
                            title="CollateralMonitor model study", author="CollateralMonitor")
    story = [
        Paragraph("What drives a litigation portfolio's risk?", TITLE),
        _p(f"Model study, Track B. Generated {(as_of or date.today()).isoformat()}. Assumption ranges on the demo "
           f"firms and a study of {len(study.firms)} synthetic firms. All portfolios are synthetic.", SUBTITLE),
        Spacer(1, 6), Paragraph("The answer in four questions", SECTION), _cards(summary_cards(study, demo)),
        Paragraph("The findings in numbers", SECTION), *_bullets(findings(study, demo)),
        PageBreak(),
        *_ranges_section(demo, version),
        *_study_section(study),
        PageBreak(),
        Paragraph("Appendix", TITLE),
        Paragraph("A1. How to read this", SECTION), *_bullets(CAVEATS),
        Paragraph("A2. Where it comes from", SECTION),
        *_bullets(["docs/assumption_ranges_plan.md and docs/firm_study_plan.md: each plan was written before any "
                   "results, with dated addenda for every later change.",
                   "docs/firm_study/firms.csv and analysis.csv: one row per firm, and every feature against every "
                   "result, written by python -m app.firm_study.",
                   "docs/assumption_ranges.md and docs/firm_study.md: the full write-ups."]),
        KeepTogether([Paragraph("A3. Glossary", SECTION), _glossary()]),
    ]
    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return buffer.getvalue()


def _glossary() -> Table:
    rows = [[Paragraph(f"<b>{escape(term)}</b>", CELL), Paragraph(escape(text), CELL)] for term, text in GLOSSARY]
    table = Table(rows, colWidths=[WIDTH * 0.22, WIDTH * 0.78], hAlign="LEFT")
    table.setStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 2),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 2)])
    return table


def _footer(canvas, doc) -> None:
    canvas.saveState()
    canvas.setFont("Helvetica", 7)
    canvas.setFillColor(colors.grey)
    canvas.drawString(doc.leftMargin, 0.4 * inch,
                      f"CollateralMonitor: model study. Synthetic portfolios; decision support, not a prediction. "
                      f"Page {doc.page}")
    canvas.restoreState()


# ---------- the demo firms, from the database ----------

SETTINGS = {"point": None, "ranges": (10.0, 0.5, True), "own": (10.0, 0.5, False), "kappa_5": (5.0, 0.5, True),
            "kappa_30": (30.0, 0.5, True), "sigma_quarter": (10.0, 0.25, True)}


def demo_ranges(name: str, cases, terms, model) -> DemoRanges:
    """One firm under every setting the report shows (docs/assumption_ranges_plan.md)."""
    from app.analytics import ALERT_CORRELATIONS, ALERT_SCENARIOS, ALERT_SEED
    from engine.scenario_caps import CapRules
    from engine.simulation import Ranges, build_sim_cases, simulate_portfolio
    from engine.uncertainty import wilson_interval
    from engine.valuation import DEFAULT_DISCOUNT_RATE

    sim_cases = build_sim_cases(cases, model)
    runs = {}
    for key, setting in SETTINGS.items():
        r = simulate_portfolio(
            sim_cases, ALERT_SCENARIOS, ALERT_SEED, float(DEFAULT_DISCOUNT_RATE), float(terms.outstanding),
            correlations=ALERT_CORRELATIONS, min_coverage_ratio=float(terms.min_coverage_ratio),
            cap_rules=CapRules.from_terms(terms.advance_rates, terms.concentration_limits),
            ranges=Ranges(*setting) if setting else None)
        low, high = wilson_interval(r.exact_breach_probability, r.n_scenarios)
        runs[key] = RunFigures(r.mean, r.p10, r.p90, r.shortfall_probability, r.exact_breach_probability, low, high)
    return DemoRanges(name, float(terms.outstanding), **runs)


def gather_demo_ranges(session, names: list[str] | None = None) -> tuple[list[DemoRanges], int]:
    """Every firm with a loan and at least one case (or only `names`, the signed-in user's), under the version in
    force; and that version's number."""
    from sqlalchemy import select

    from app import assumptions
    from app.models import Facility, Firm
    from app.services import load_case_inputs, load_facility_terms

    version = assumptions.in_force(session)
    model = assumptions.model_for(version)
    firms = session.scalars(select(Firm.name).join(Facility, Facility.firm_id == Firm.id).order_by(Firm.name)).all()
    out = []
    for name in firms:
        if names is not None and name not in names:
            continue
        cases = load_case_inputs(session, name)
        if cases:
            out.append(demo_ranges(name, cases, load_facility_terms(session, name), model))
    return out, version.id


def main(argv: list[str] | None = None) -> None:
    from app.database import SessionLocal
    from app.model_study_content import load_study

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--write", metavar="PATH", default="../docs/model_study_report.pdf",
                        help="where to save the PDF")
    args = parser.parse_args(argv)
    with SessionLocal() as session:
        demo, version = gather_demo_ranges(session)
    pdf = render_model_study_pdf(load_study(), demo, version)
    Path(args.write).write_bytes(pdf)
    print(f"wrote {args.write} ({len(pdf):,} bytes)")


if __name__ == "__main__":
    main()
