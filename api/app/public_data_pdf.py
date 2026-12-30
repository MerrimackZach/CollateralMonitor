"""The public-data validation report as a PDF (Track B).

    python -m app.public_data_pdf                                   # writes ../docs/public_data_report.pdf
    python -m app.public_data_pdf --write some/other/path.pdf

Built around four questions a lender asks: how long, how much, where is the
risk, and what it does to the loan. Numbers and sentences come from
app/public_data_content.py, charts from app/public_data_charts.py; this file
only lays them out. Needs the seeded database for the demo firms.
"""
from __future__ import annotations

import argparse
import os
from datetime import date
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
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

from app import public_data_charts as charts
from app.public_data_content import (
    CASE_TYPES,
    CAVEATS,
    EXAMPLE_FEE,
    EXAMPLE_NOTE,
    GLOSSARY,
    LABEL,
    NEXT_STEPS,
    FirmRevaluation,
    PublicData,
    findings,
    load_public_data,
    map_label,
    missing,
    months,
    pct,
    row,
    section_notes,
    short_name,
    summary_cards,
    top_effects,
    typical_mdl,
    verdict,
    worked_example,
)
from app.report_pdf import BODY, CELL, SECTION, SMALL, SUBTITLE, TITLE, _table, money

# The validation scripts' output files. PUBLIC_DATA_DIR overrides it (the API container mounts them elsewhere).
OUTPUT = Path(os.getenv("PUBLIC_DATA_DIR") or Path(__file__).resolve().parents[2] / "validation" / "output")
WIDTH = letter[0] - 1.2 * inch  # page width inside the margins
MDL_LINES, MDL_ROWS = 6, 14
BULLET = ParagraphStyle("bullet", parent=BODY, leftIndent=8, firstLineIndent=-8, spaceAfter=3)
CAPTION = ParagraphStyle("caption", parent=SMALL, fontName="Helvetica-Oblique", spaceAfter=6)
CARD_Q = ParagraphStyle("card_q", parent=BODY, fontName="Helvetica-Bold", fontSize=9.5, leading=12, spaceAfter=3)
CARD_TEXT = ParagraphStyle("card_text", parent=BODY, spaceAfter=4)
NOTE_HEAD = ParagraphStyle("note_head", parent=BODY, fontName="Helvetica-Bold", spaceAfter=2)
CONFIDENCE = {"Strong": "#1E7B34", "Moderate": "#B8860B", "Illustrative": "#5E6A75"}
PASS_TEXT, MISS_TEXT = colors.HexColor("#1E7B34"), colors.HexColor("#B3261E")
CARD_FILL, NOTE_FILL = colors.HexColor("#F4F6F8"), colors.HexColor("#EEF4FA")


def _p(text: str, style=BODY) -> Paragraph:
    return Paragraph(escape(text), style)


def _bullets(items: list[str]) -> list:
    return [Paragraph(f"&bull; {escape(t)}", BULLET) for t in items]


def _box(content: list, fill, width: float = WIDTH) -> Table:
    table = Table([[content]], colWidths=[width])
    table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), fill), ("LEFTPADDING", (0, 0), (-1, -1), 8),
                               ("RIGHTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 6),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    return table


def _meaning(text: str) -> Table:
    return _box([_p("What this means for a lender", NOTE_HEAD), _p(text)], NOTE_FILL)


def _section(title: str, intro: str) -> list:
    return [CondPageBreak(2.2 * inch), Paragraph(title, SECTION), _p(intro), Spacer(1, 4)]


# ---------- page 1: the lender summary ----------

def _card(card) -> list:
    color = CONFIDENCE.get(card.confidence, "#5E6A75")
    return [
        _p(card.question, CARD_Q),
        _p(card.answer, CARD_TEXT),
        Paragraph(f'<font color="{color}"><b>Confidence: {escape(card.confidence)}.</b></font> '
                  f"{escape(card.why_confident)}", CARD_TEXT),
        Paragraph(f"<b>For a lender:</b> {escape(card.meaning)}", CARD_TEXT),
    ]


def _cards(cards) -> Table:
    cells = [_card(c) for c in cards] + [[]] * (len(cards) % 2)
    rows = [cells[i:i + 2] for i in range(0, len(cells), 2)]
    table = Table(rows, colWidths=[WIDTH / 2] * 2)
    table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BACKGROUND", (0, 0), (-1, -1), CARD_FILL),
                               ("LINEAFTER", (0, 0), (0, -1), 4, colors.white),
                               ("LINEBELOW", (0, 0), (-1, -2), 4, colors.white),
                               ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                               ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    return table


# ---------- 1. how long ----------

def _gap_months(model, public) -> str:
    if missing(public):
        return "court median not reached"
    diff = float(model) - float(public)
    return f"model {abs(diff):.1f} months {'slower' if diff > 0 else 'faster'}"


def _gap_points(model, public, more: str, less: str) -> str:
    diff = (float(model) - float(public)) * 100
    return "the same" if abs(diff) < 0.05 else f"model {abs(diff):.1f} pts {more if diff > 0 else less}"


def _timing(data: PublicData, note: str) -> list:
    res = {t: row(data.results, t) for t in CASE_TYPES}
    medians = charts.dumbbell(
        [(LABEL[t].capitalize() if t != "pi" else "PI", float(r["model_median_months"]),
          float(r["public_median_months"]) if not missing(r["public_median_months"]) else 60.0,
          _gap_months(r["model_median_months"], r["public_median_months"])) for t, r in res.items()],
        0, 60, lambda v: f"{v:.0f}", [0, 12, 24, 36, 48, 60], WIDTH, "Median months from filing to resolution",
        value_fmt=lambda v: f"{v:.1f}")
    open3 = charts.dumbbell(
        [(LABEL[t].capitalize() if t != "pi" else "PI", float(r["model_open_3y"]), float(r["public_open_3y"]),
          _gap_points(r["model_open_3y"], r["public_open_3y"], "more", "fewer") + " still open")
         for t, r in res.items()],
        0, 1, lambda v: f"{v:.0%}", [0, 0.25, 0.5, 0.75, 1], WIDTH, "Share of cases still open 3 years after filing")
    curves = []
    for t in CASE_TYPES:
        c = data.curves[data.curves["case_type"].eq(t)]
        pts = lambda col: list(zip(c["months"].astype(float), c[col].astype(float)))  # noqa: E731
        curves.append((LABEL[t].capitalize() if t != "pi" else "PI", pts("public"), pts("public_low"),
                       pts("public_high"), pts("model")))
    panels = []
    for t in CASE_TYPES:
        a, b = row(data.stages, t, stage="discovery"), row(data.stages, t, stage="settlement_talks")
        val = lambda v: None if missing(v) else float(v)  # noqa: E731
        panels.append((LABEL[t].capitalize() if t != "pi" else "PI", val(a["model_median_months"]),
                       val(b["model_median_months"]), val(a["public_median_months"]),
                       val(b["public_median_months"])))
    rising = [p[0] for p in panels if p[3] is not None and p[4] is not None and p[4] > p[3]]
    rise_text = (f"court data's rise for {', '.join(rising)}: a case that has already run long tends to run longer."
                 if rising else "court data's do not.")
    return [
        *_section("1. How long do cases take?",
                  "Every federal case of each type filed since October 2021, followed to September 2026, against "
                  "the model's assumption for a case at filing."),
        medians, open3,
        _p("How to read: the diamond is the model, the dot is court data; the longer the line, the bigger the "
           "difference. The model is slower than court data on the median, which is the cautious direction.",
           CAPTION),
        KeepTogether([charts.open_curves(curves, WIDTH),
                      _p("How to read: the share of cases still open at each age. The model (dashed) expects almost "
                         "every case to end in a narrow window; real cases (solid) end steadily over years, and a "
                         "long tail is still open at five years.", CAPTION)]),
        KeepTogether([charts.time_left(panels, WIDTH),
                      _p("How to read: median months left for cases that are still open at 12 and at 24 months. "
                         "The model's lines fall (later stages are shorter); " + rise_text, CAPTION)]),
        _meaning(note),
    ]


# ---------- 2. how much ----------

def _recovery(data: PublicData, note: str) -> list:
    rec = {t: row(data.recovery, t) for t in CASE_TYPES}
    chart = charts.dumbbell(
        [(LABEL[t].capitalize() if t != "pi" else "PI", float(r["model_recovery"]), float(r["narrow_estimate"]),
          _gap_points(r["model_recovery"], r["narrow_estimate"], "higher", "lower")) for t, r in rec.items()],
        0, 1, lambda v: f"{v:.0%}", [0, 0.25, 0.5, 0.75, 1], WIDTH, "Chance of recovery for a case at filing")
    wins = ", ".join(f"{LABEL[t]} {pct(r['plaintiff_win_rate'])}" for t, r in rec.items())
    return [
        *_section("2. How much do cases recover?",
                  "Court data does not record payments, so recovery is read from how cases ended: settled, a "
                  "consent judgment, a judgment for the plaintiff, or a voluntary dismissal more than 180 days "
                  "after filing (usually a quiet settlement)."),
        chart,
        _p(f"How to read: as above. When a judge decides a case, plaintiffs win {wins} of the time; few cases get "
           "that far, so this is context, not a test.", CAPTION),
        _meaning(note),
    ]


# ---------- 3. where the risk is ----------

def _risk(data: PublicData, note: str) -> list:
    rows = []
    for t in CASE_TYPES:
        for _, e in top_effects(data.cox, t, 3).iterrows():
            ref = data.cox[data.cox["case_type"].eq(t) & data.cox["factor"].eq(e["factor"])
                           & data.cox["reference"].astype(bool)]["level"]
            rows.append((LABEL[t].capitalize() if t != "pi" else "PI", str(e["level"]), float(e["hazard_ratio"]),
                         float(e["ratio_low"]), float(e["ratio_high"]), str(ref.iloc[0]) if len(ref) else ""))
    out = _section("3. Where is the risk?",
                   "What makes a case slow or fast, holding the other factors fixed, and how differently the "
                   "large mass-tort MDLs have gone.")
    if rows:
        out += [charts.forest(rows, WIDTH),
                _p("How to read: each square is one kind of case compared with the most common kind in its group, "
                   "named under the group (Cox hazard ratio, log scale, with its 95% range). Left of the line is "
                   "slower. In PI and mass torts the biggest effects are courts, and one court usually means one "
                   "mass action or MDL. Very large ratios can come from paper closures (grey on the map below).",
                   CAPTION)]
    if not data.mdls.empty:
        mt = row(data.results, "mass_tort")
        points = [(map_label(m["litigation"]), float(m["open_at_36_months"]), float(m["narrow_recovery"]),
                   int(m["cases"]), float(m["paper_closures"]) > 0.5) for _, m in data.mdls.iterrows()
                  if not missing(m["narrow_recovery"])]
        model = (float(mt["model_open_3y"]), float(row(data.recovery, "mass_tort")["model_recovery"]))
        out += [KeepTogether([charts.mdl_map(points, model, WIDTH),
                              _p("How to read: each bubble is one MDL with at least 500 cases, sized by cases, "
                                 "placed by how many are still open at 3 years and how much has been recovered so "
                                 "far. Grey bubbles are mostly paper closures. The model's single assumption sits "
                                 "where almost no real MDL is.", CAPTION)])]
    return out + [_meaning(note)]


# ---------- 4. the loan ----------

def _loan(data: PublicData, firms: list[FirmRevaluation], note: str) -> list:
    example = [["Case at filing", "Scenario", "Chance", "Years", "Expected fee", "Present value"]]
    for r in worked_example(data.inputs):
        example.append([f"{LABEL[r['case_type']].capitalize() if r['case_type'] != 'pi' else 'PI'}, "
                        f"${EXAMPLE_FEE:,.0f} fee", charts.SHORT.get(r["scenario"], r["scenario"]),
                        f"{r['probability']:.1%}", f"{r['years']}", money(r["expected_fee"]),
                        money(r["present_value"])])
    out = _section("4. What does it do to the loan?",
                   "The demo firms re-valued with the app's own valuation, borrowing-base and covenant code, "
                   "swapping in court-data figures one at a time. Nothing in the app is changed.")
    out += [_table(example, [WIDTH * 0.22, WIDTH * 0.22, WIDTH * 0.11, WIDTH * 0.1, WIDTH * 0.17, WIDTH * 0.18],
                   numeric_from=2),
            _p("A worked example. " + EXAMPLE_NOTE + " \"Both\" uses court-data recovery and timing; for mass "
               "torts the pooled court-data timing is set mostly by one fast MDL, so the typical-MDL row is the "
               "more realistic mass-tort case.", CAPTION)]
    if firms:
        out += [KeepTogether([
            charts.coverage_bars([(f.name, float(f.min_coverage_ratio),
                                   [(r.scenario, float(r.coverage_ratio or 0), r.coverage_breached)
                                    for r in f.results]) for f in firms], WIDTH),
            _p("How to read: the further a bar is right of the dashed line, the more room before the covenant "
               "breaks. Grey is today's model.", CAPTION)])]
        table = [["Firm", "Borrowing base today", "Worst scenario", "Change", "Shortfall today", "Shortfall then"]]
        for f in firms:
            current = f.results[0]
            worst = min(f.results[1:], key=lambda r: r.borrowing_base) if len(f.results) > 1 else current
            change = (worst.borrowing_base / current.borrowing_base - 1) * 100 if current.borrowing_base else 0
            table.append([f.name, money(current.borrowing_base), charts.SHORT.get(worst.scenario, worst.scenario),
                          f"{change:+.1f}%", money(current.shortfall), money(worst.shortfall)])
        out += [_table(table, [WIDTH * 0.2, WIDTH * 0.17, WIDTH * 0.2, WIDTH * 0.1, WIDTH * 0.16, WIDTH * 0.17],
                       numeric_from=1), Spacer(1, 6)]
    return out + [_meaning(note)]


# ---------- appendix ----------

def _tests_table(data: PublicData) -> Table:
    res = {t: row(data.results, t) for t in CASE_TYPES}
    fits = {t: row(data.fits, t) for t in CASE_TYPES}
    stage = {(t, s): row(data.stages, t, stage=s) for t in CASE_TYPES for s in ("discovery", "settlement_talks")}
    rec = {t: row(data.recovery, t) for t in CASE_TYPES}

    def mean_cell(t):
        return verdict(fits[t]["mean_pass"]) if bool(fits[t]["shape_ok"]) else "not meaningful"

    rows = [
        ["Test (written down before the analysis ran)", "PI", "Class action", "Mass tort"],
        ["1. Median time from filing", *[verdict(res[t]["median_pass"]) for t in CASE_TYPES]],
        ["1. Share open at 3 years", *[verdict(res[t]["open_3y_pass"]) for t in CASE_TYPES]],
        ["2. Recovery inside the public range", *[verdict(res[t]["recovery_pass"]) for t in CASE_TYPES]],
        ["3. Whole curve within 10 points", *[verdict(fits[t]["curve_pass"]) for t in CASE_TYPES]],
        ["4. Mean time (fitted)", *[mean_cell(t) for t in CASE_TYPES]],
        ["4. Spread of times (fitted)", *[verdict(fits[t]["sigma_pass"]) for t in CASE_TYPES]],
        ["5. Time left at 12 months", *[verdict(stage[(t, "discovery")]["stage_pass"]) for t in CASE_TYPES]],
        ["5. Time left at 24 months", *[verdict(stage[(t, "settlement_talks")]["stage_pass"]) for t in CASE_TYPES]],
        ["6. Recovery, narrowed", *[verdict(rec[t]["recovery_pass"]) for t in CASE_TYPES]],
    ]
    table = _table(rows, [WIDTH * 0.43] + [WIDTH * 0.19] * 3)
    for i, r in enumerate(rows[1:], start=1):
        for j, cell in enumerate(r[1:], start=1):
            color = {"pass": PASS_TEXT, "miss": MISS_TEXT}.get(cell)
            if color:
                table.setStyle([("TEXTCOLOR", (j, i), (j, i), color)])
    return table


def _mdl_appendix(data: PublicData) -> list:
    if data.mdls.empty:
        return []
    typ = typical_mdl(data.mdls)
    mt, rec = row(data.results, "mass_tort"), row(data.recovery, "mass_tort")
    summary = _table([
        ["Mass torts", "Typical MDL", "Pooled", "Model"],
        ["Median months to resolution", months(typ["median_months"]), months(mt["public_median_months"]),
         months(mt["model_median_months"])],
        ["Share open at 3 years", pct(typ["open_at_36_months"]), pct(mt["public_open_3y"]), pct(mt["model_open_3y"])],
        ["Recovery so far", pct(typ["narrow_recovery"]), pct(rec["narrow_estimate"]), pct(rec["model_recovery"])],
    ], [WIDTH * 0.40] + [WIDTH * 0.20] * 3)
    lines = []
    for _, m in data.mdls.head(MDL_LINES).iterrows():
        c = data.mdl_curves[data.mdl_curves["mdl"].astype(str).eq(str(m["mdl"]))]
        lines.append((map_label(m["litigation"], 30), list(zip(c["months"].astype(float),
                                                               c["share_open"].astype(float)))))
    model = data.curves[data.curves["case_type"].eq("mass_tort")]
    rows = [["MDL", "Cases", "Median mo", "Open 3 yrs", "Recovery", "Paper closed", "JPML done"]]
    for _, m in data.mdls.head(MDL_ROWS).iterrows():
        rows.append([Paragraph(escape(f"{m['mdl']} {short_name(m['litigation'], 34)}"), CELL), f"{int(m['cases']):,}",
                     months(m["median_months"]), pct(m["open_at_36_months"]), pct(m["narrow_recovery"]),
                     pct(m["paper_closures"]), pct(m.get("jpml_resolved_share"))])
    return [
        Paragraph("A3. Mass torts, MDL by MDL", SECTION), summary, Spacer(1, 6),
        charts.mdl_lines(lines, list(zip(model["months"].astype(float), model["model"].astype(float))), WIDTH),
        _table(rows, [WIDTH * 0.34, WIDTH * 0.10, WIDTH * 0.11, WIDTH * 0.11, WIDTH * 0.11, WIDTH * 0.11,
                      WIDTH * 0.12]),
        _p(f"The {min(MDL_ROWS, len(data.mdls))} largest of {len(data.mdls)} MDLs with at least 500 cases. Typical "
           "MDL: each MDL counted once (median across MDLs); pooled: every case counted once. Paper closed: stays "
           "and statistical closings among resolved cases. JPML done: share of every action ever in the MDL that has "
           "left it, from the latest panel report.", SMALL),
    ]


def _firm_tables(firms: list[FirmRevaluation]) -> list:
    out = [Paragraph("A4. Every scenario, every firm", SECTION)]
    for firm in firms:
        current = firm.results[0]
        rows = [["Scenario", "Present value", "Borrowing base", "Shortfall", f"Coverage (min {firm.min_coverage_ratio}x)"]]
        for r in firm.results:
            change = "" if r is current or not current.borrowing_base else \
                f" ({(r.borrowing_base / current.borrowing_base - 1) * 100:+.1f}%)"
            cov = "n/a" if r.coverage_ratio is None else f"{r.coverage_ratio}x {'BREACH' if r.coverage_breached else 'ok'}"
            rows.append([r.scenario, money(r.present_value), money(r.borrowing_base) + change, money(r.shortfall), cov])
        out += [KeepTogether([_p(firm.name, BODY), _table(rows, [WIDTH * 0.32, WIDTH * 0.16, WIDTH * 0.22,
                                                               WIDTH * 0.13, WIDTH * 0.17])]), Spacer(1, 6)]
    return out


def _glossary() -> Table:
    rows = [[Paragraph(f"<b>{escape(term)}</b>", CELL), Paragraph(escape(text), CELL)] for term, text in GLOSSARY]
    table = Table(rows, colWidths=[WIDTH * 0.2, WIDTH * 0.8], hAlign="LEFT")
    table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 2),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
    return table


# ---------- the document ----------

def render_public_pdf(data: PublicData, firms: list[FirmRevaluation], as_of: date | None = None) -> bytes:
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter, leftMargin=0.6 * inch, rightMargin=0.6 * inch,
                            topMargin=0.5 * inch, bottomMargin=0.6 * inch,
                            title="Public-data validation of the CollateralMonitor assumptions",
                            author="CollateralMonitor")
    notes = section_notes(data, firms)
    story = [
        Paragraph("Do the model's assumptions match real court data?", TITLE),
        _p(f"Public-data validation, Track B. Generated {(as_of or date.today()).isoformat()} from the FJC "
           "Integrated Database (federal civil cases filed October 2021 to September 2026) and JPML MDL reports. "
           "The demo firms are synthetic.", SUBTITLE),
        Spacer(1, 6), Paragraph("The answer in four questions", SECTION), _cards(summary_cards(data, firms)),
        Paragraph("The findings in numbers", SECTION), *_bullets(findings(data, firms)),
        PageBreak(),
        *_timing(data, notes["timing"]),
        *_recovery(data, notes["recovery"]),
        *_risk(data, notes["risk"]),
        *_loan(data, firms, notes["loan"]),
        PageBreak(),
        Paragraph("Appendix", TITLE),
        Paragraph("A1. Every test", SECTION),
        _p("Six tests, each with a pass mark committed before any analysis ran. A miss says the model's figure is "
           "outside the mark; the sections above say by how much and in which direction."),
        Spacer(1, 3), _tests_table(data),
        Paragraph("A2. How the data was used", SECTION), *_bullets(CAVEATS),
        *_mdl_appendix(data),
        *_firm_tables(firms),
        KeepTogether([Paragraph("A5. What to look at next", SECTION), *_bullets(NEXT_STEPS)]),
        KeepTogether([Paragraph("A6. Glossary", SECTION), _glossary()]),
    ]
    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return buffer.getvalue()


def _footer(canvas, doc) -> None:
    canvas.saveState()
    canvas.setFont("Helvetica", 7)
    canvas.setFillColor(colors.grey)
    canvas.drawString(doc.leftMargin, 0.4 * inch,
                      f"CollateralMonitor: public-data validation. Synthetic portfolios, public court data. "
                      f"Page {doc.page}")
    canvas.restoreState()


def gather_firms(session, names: list[str] | None = None) -> list[FirmRevaluation]:
    """Each firm (or only `names`, the signed-in user's) re-valued under the public-data what-ifs."""
    from sqlalchemy import select

    from app.models import Firm
    from app.public_data_report import MODEL as LOOKUP
    from app.public_data_report import firm_results
    from app.services import load_facility_terms
    from engine.public_scenarios import build_scenarios, load_public_inputs

    scenarios = build_scenarios(load_public_inputs(OUTPUT), LOOKUP)
    firms = []
    for name in session.scalars(select(Firm.name).order_by(Firm.name)).all():
        if names is not None and name not in names:
            continue
        terms = load_facility_terms(session, name)
        firms.append(FirmRevaluation(name, terms.min_coverage_ratio, firm_results(session, name, scenarios)))
    return firms


def main(argv: list[str] | None = None) -> None:
    from app.database import SessionLocal

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--write", metavar="PATH", default="../docs/public_data_report.pdf",
                        help="where to save the PDF")
    args = parser.parse_args(argv)
    with SessionLocal() as session:
        pdf = render_public_pdf(load_public_data(OUTPUT), gather_firms(session))
    Path(args.write).write_bytes(pdf)
    print(f"wrote {args.write} ({len(pdf):,} bytes)")


if __name__ == "__main__":
    main()
