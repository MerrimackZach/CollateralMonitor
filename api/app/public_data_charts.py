"""Charts for the public-data PDF, drawn with reportlab's own graphics (no extra library).

Each function returns a Drawing that the layout in app/public_data_pdf.py places
on the page. They draw numbers they are given; they never compute results.
"""
from __future__ import annotations

import math

from reportlab.graphics.charts.legends import Legend
from reportlab.graphics.charts.lineplots import LinePlot
from reportlab.graphics.shapes import Circle, Drawing, Line, Polygon, Rect, String
from reportlab.lib import colors

PUBLIC = colors.HexColor("#1F4E79")  # court data
BAND = colors.HexColor("#A9C4DE")
MODEL = colors.HexColor("#C0504D")  # the model's assumption
GREY = colors.HexColor("#8A8F94")
LIGHT = colors.HexColor("#D5D9DD")
INK = colors.HexColor("#333333")
FONT, BOLD = "Helvetica", "Helvetica-Bold"


def _text(d: Drawing, x, y, text, size=7, anchor="start", color=INK, bold=False) -> None:
    d.add(String(x, y, text, fontSize=size, fontName=BOLD if bold else FONT, fillColor=color, textAnchor=anchor))


def _key(d: Drawing, x, y, items: list[tuple]) -> None:
    """A one-line legend: (color, label, shape) with shape "dot", "line", "dash" or "diamond"."""
    for color, label, shape in items:
        if shape == "dot":
            d.add(Circle(x + 3, y + 2.5, 3, fillColor=color, strokeColor=None))
        elif shape == "diamond":
            d.add(Polygon([x + 3, y - 1, x + 6.5, y + 2.5, x + 3, y + 6, x - 0.5, y + 2.5], fillColor=color,
                          strokeColor=None))
        else:
            d.add(Line(x, y + 2.5, x + 12, y + 2.5, strokeColor=color, strokeWidth=1.5,
                       strokeDashArray=[3, 2] if shape == "dash" else None))
        _text(d, x + 16, y, label)
        x += 26 + len(label) * 3.4


# ---------- model vs court data, side by side ----------

def dumbbell(rows: list[tuple[str, float, float, str]], lo: float, hi: float, fmt, ticks: list[float],
             width: float, title: str, value_fmt=None) -> Drawing:
    """One row per case type: the model's value and court data's on one scale, joined by a line.

    rows: (label, model value, court value, gap text such as "model 8.9 months slower").
    fmt labels the axis; value_fmt (default fmt) labels the two dots.
    """
    value_fmt = value_fmt or fmt
    left, right, row_h = 78, 150, 26
    plot_w = width - left - right
    height = 30 + row_h * len(rows) + 14
    d = Drawing(width, height)
    _text(d, 0, height - 10, title, 8, bold=True)
    _key(d, left + plot_w - 110, height - 10, [(MODEL, "Model", "diamond"), (PUBLIC, "Court data", "dot")])
    x = lambda v: left + (min(max(v, lo), hi) - lo) / (hi - lo) * plot_w  # noqa: E731
    base = 20
    for t in ticks:
        d.add(Line(x(t), base, x(t), base + row_h * len(rows), strokeColor=LIGHT, strokeWidth=0.5))
        _text(d, x(t), base - 9, fmt(t), 6.5, "middle", GREY)
    for i, (label, model, public, gap) in enumerate(rows):
        y = base + row_h * (len(rows) - i) - row_h / 2
        _text(d, 0, y - 2.5, label, 7.5)
        d.add(Line(x(model), y, x(public), y, strokeColor=LIGHT, strokeWidth=3))
        d.add(Circle(x(public), y, 4, fillColor=PUBLIC, strokeColor=colors.white, strokeWidth=1))
        d.add(Polygon([x(model), y - 4.5, x(model) + 4.5, y, x(model), y + 4.5, x(model) - 4.5, y],
                      fillColor=MODEL, strokeColor=colors.white, strokeWidth=1))
        close = abs(x(model) - x(public)) < 22
        for v, color, below in ((model, MODEL, False), (public, PUBLIC, close)):
            _text(d, x(v), y - 12 if below else y + 6.5, value_fmt(v), 6.5, "middle", color)
        _text(d, left + plot_w + 10, y - 2.5, gap, 7, color=INK)
    return d


# ---------- time left as cases age ----------

def time_left(panels: list[tuple[str, float, float, float, float]], width: float) -> Drawing:
    """Slope charts: median months left for cases still open at 12 and at 24 months.

    panels: (label, model at 12, model at 24, court at 12, court at 24).
    """
    height, n = 160, len(panels)
    w = width / n
    top = max(v for p in panels for v in p[1:] if v is not None) * 1.15
    d = Drawing(width, height)
    y = lambda v: 38 + v / top * (height - 60)  # noqa: E731
    for i, (label, m12, m24, p12, p24) in enumerate(panels):
        x0, x1 = i * w + 40, i * w + w - 30
        _text(d, (x0 + x1) / 2, height - 10, label, 8, "middle", bold=True)
        for xx, text in ((x0, "open at 12 mo"), (x1, "open at 24 mo")):
            d.add(Line(xx, 38, xx, height - 20, strokeColor=LIGHT, strokeWidth=0.5))
            _text(d, xx, 26, text, 6.5, "middle", GREY)
        for a, b, color, dash in ((m12, m24, MODEL, [3, 2]), (p12, p24, PUBLIC, None)):
            if a is None or b is None:
                continue
            d.add(Line(x0, y(a), x1, y(b), strokeColor=color, strokeWidth=1.8, strokeDashArray=dash))
            for xx, v, anchor, dx in ((x0, a, "end", -5), (x1, b, "start", 5)):
                d.add(Circle(xx, y(v), 2.8, fillColor=color, strokeColor=None))
                _text(d, xx + dx, y(v) - 2.5, f"{v:.1f}", 6.5, anchor, color)
    _key(d, 40, 4, [(MODEL, "Model: median months left", "dash"), (PUBLIC, "Court data: median months left", "line")])
    return d


# ---------- the share still open, by age ----------

def _plot(width: float, height: float, series, styles: list[dict], title: str) -> Drawing:
    d = Drawing(width, height)
    plot = LinePlot()
    plot.x, plot.y, plot.width, plot.height = 32, 22, width - 42, height - 40
    plot.data = series
    for i, s in enumerate(styles):
        plot.lines[i].strokeColor = s["color"]
        plot.lines[i].strokeWidth = s.get("width", 1.2)
        if s.get("dash"):
            plot.lines[i].strokeDashArray = s["dash"]
    plot.xValueAxis.valueMin, plot.xValueAxis.valueMax = 0, 60
    plot.xValueAxis.valueSteps = [0, 12, 24, 36, 48, 60]
    plot.yValueAxis.valueMin, plot.yValueAxis.valueMax = 0, 1
    plot.yValueAxis.valueSteps = [0, 0.25, 0.5, 0.75, 1]
    plot.yValueAxis.labelTextFormat = lambda v: f"{v:.0%}"
    for axis in (plot.xValueAxis, plot.yValueAxis):
        axis.labels.fontSize = 6.5
        axis.labels.fontName = FONT
    d.add(plot)
    _text(d, width / 2, height - 10, title, 8, "middle", bold=True)
    _text(d, width / 2, 4, "months since filing", 6.5, "middle", GREY)
    return d


def open_curves(curves: list[tuple[str, list, list, list, list]], width: float) -> Drawing:
    """Small multiples: court data (with its 95% band) against the model, one panel per case type.

    curves: (title, public points, low points, high points, model points), points as (month, share).
    """
    w, h = width / len(curves), 150
    d = Drawing(width, h + 18)
    for i, (title, public, low, high, model) in enumerate(curves):
        chart = _plot(w, h, [low, high, public, model],
                      [{"color": BAND, "width": 0.6}, {"color": BAND, "width": 0.6}, {"color": PUBLIC},
                       {"color": MODEL, "dash": [3, 2]}], title)
        chart.shift(i * w, 18)
        d.add(chart)
    _key(d, 40, 4, [(PUBLIC, "Court data (Kaplan-Meier)", "line"), (BAND, "95% band", "line"),
                    (MODEL, "Model", "dash")])
    return d


def mdl_lines(lines: list[tuple[str, list]], model: list, width: float) -> Drawing:
    """The largest MDLs' share still open, with the model's mass-tort curve."""
    palette = ["#1F4E79", "#2E8B57", "#B8860B", "#6A3D9A", "#008B8B", "#8B4513"]
    series = [pts for _, pts in lines] + [model]
    styles = [{"color": colors.HexColor(c)} for c in palette[: len(lines)]] + [{"color": MODEL, "dash": [3, 2]}]
    d = Drawing(width, 190)
    d.add(_plot(width * 0.62, 190, series, styles, "Share of cases still open, largest MDLs"))
    legend = Legend()
    legend.x, legend.y, legend.fontSize, legend.fontName, legend.alignment = width * 0.65, 165, 7, FONT, "right"
    legend.columnMaximum, legend.dy = len(series), 8
    legend.colorNamePairs = [(colors.HexColor(c), name) for c, (name, _) in zip(palette, lines)] + \
        [(MODEL, "Model, mass torts")]
    d.add(legend)
    return d


# ---------- what drives speed ----------

def forest(rows: list[tuple[str, str, float, float, float, str]], width: float) -> Drawing:
    """Hazard ratios with 95% intervals on a log scale. rows: (group, level, ratio, low, high, compared with)."""
    left, right, row_h = 200, 46, 15
    plot_w = width - left - right
    values = [v for r in rows for v in r[2:5]]
    lo = 10 ** math.floor(math.log10(min(values + [0.5])))
    hi = 10 ** math.ceil(math.log10(max(values + [2])))
    x = lambda v: left + (math.log10(v) - math.log10(lo)) / (math.log10(hi) - math.log10(lo)) * plot_w  # noqa: E731
    height = 40 + row_h * len(rows)
    d = Drawing(width, height)
    base = 22
    exp = int(math.log10(lo))
    while 10 ** exp <= hi:
        t = 10 ** exp
        d.add(Line(x(t), base, x(t), base + row_h * len(rows), strokeColor=LIGHT, strokeWidth=0.5))
        _text(d, x(t), base - 9, f"{t:g}", 6.5, "middle", GREY)
        exp += 1
    d.add(Line(x(1), base, x(1), base + row_h * len(rows), strokeColor=INK, strokeWidth=0.8))
    _text(d, x(1) - 4, height - 10, "slower", 7, "end", MODEL, bold=True)
    _text(d, x(1) + 4, height - 10, "faster", 7, "start", PUBLIC, bold=True)
    previous = None
    for i, (group, level, ratio, low, high, reference) in enumerate(rows):
        y = base + row_h * (len(rows) - i) - row_h / 2
        if group != previous:
            _text(d, 0, y - 2.5, group, 7.5, bold=True)
            _text(d, 0, y - 10.5, f"vs {reference[:20]}", 6, color=GREY)
            previous = group
        _text(d, 78, y - 2.5, level if len(level) <= 30 else level[:28] + "...", 7)
        color = PUBLIC if ratio > 1 else MODEL
        d.add(Line(x(low), y, x(high), y, strokeColor=color, strokeWidth=1.2))
        d.add(Rect(x(ratio) - 2.5, y - 2.5, 5, 5, fillColor=color, strokeColor=None))
        _text(d, left + plot_w + 6, y - 2.5, f"{ratio:.2f}", 7)
    return d


# ---------- the MDL map ----------

def mdl_map(points: list[tuple[str, float, float, int, bool]], model: tuple[float, float], width: float) -> Drawing:
    """Each MDL by speed (share open at 3 years) and recovery so far, sized by cases.

    points: (name, share open, recovery, cases, mostly paper closures); model: (share open, recovery).
    """
    height, left, bottom = 250, 34, 38
    plot_w, plot_h = width - left - 10, height - bottom - 14
    x = lambda v: left + (v * 100 + 6) / 112 * plot_w  # noqa: E731
    y = lambda v: bottom + (v * 100 + 6) / 112 * plot_h  # noqa: E731
    d = Drawing(width, height)
    for t in (0, 0.25, 0.5, 0.75, 1):
        d.add(Line(x(t), bottom, x(t), bottom + plot_h, strokeColor=LIGHT, strokeWidth=0.5))
        d.add(Line(left, y(t), left + plot_w, y(t), strokeColor=LIGHT, strokeWidth=0.5))
        _text(d, x(t), bottom - 9, f"{t:.0%}", 6.5, "middle", GREY)
        _text(d, left - 4, y(t) - 2.5, f"{t:.0%}", 6.5, "end", GREY)
    _text(d, left + plot_w / 2, 4, "Share still open at 3 years (slower to the right)", 7, "middle", GREY)
    _text(d, 2, bottom + plot_h + 4, "Recovery so far", 7, color=GREY)
    for tx, ty, label, anchor in ((x(0), y(1.03), "Fast, paid", "start"), (x(1), y(1.03), "Slow, paying", "end"),
                                  (x(0), bottom - 20, "Fast, little paid", "start"),
                                  (x(1), bottom - 20, "Stuck, little paid", "end")):
        _text(d, tx, ty, label, 7, anchor, GREY, bold=True)
    biggest = max(p[3] for p in points) if points else 1
    mx, my = x(model[0]), y(model[1])
    placed: list[tuple[float, float, float, float]] = [(mx - 40, my - 6, mx + 6, my + 6)]
    for name, open3, recovery, cases, paper in sorted(points, key=lambda p: -p[3]):
        r = 3 + 15 * math.sqrt(cases / biggest)
        fill = colors.Color(0.54, 0.56, 0.58, alpha=0.45) if paper else colors.Color(0.12, 0.31, 0.47, alpha=0.4)
        d.add(Circle(x(open3), y(recovery), r, fillColor=fill, strokeColor=GREY if paper else PUBLIC,
                     strokeWidth=0.6))
    for name, open3, recovery, cases, paper in sorted(points, key=lambda p: -p[3])[:10]:
        r = 3 + 15 * math.sqrt(cases / biggest)
        w = len(name) * 3.3
        for dx, dy, anchor in ((r + 3, -2, "start"), (-r - 3, -2, "end"), (0, r + 3, "middle"),
                               (0, -r - 8, "middle")):
            bx = x(open3) + dx - (w if anchor == "end" else w / 2 if anchor == "middle" else 0)
            box = (bx, y(recovery) + dy, bx + w, y(recovery) + dy + 7)
            inside = left <= box[0] and box[2] <= left + plot_w
            if inside and not any(box[0] < b[2] and b[0] < box[2] and box[1] < b[3] and b[1] < box[3]
                                  for b in placed):
                placed.append(box)
                _text(d, x(open3) + dx, y(recovery) + dy, name, 6.5, anchor)
                break
    d.add(Polygon([mx, my - 6, mx + 6, my, mx, my + 6, mx - 6, my], fillColor=MODEL, strokeColor=colors.white))
    _text(d, mx - 9, my - 2.5, "Model", 7, "end", MODEL, bold=True)
    return d


# ---------- the loan ----------

SHORT = {"Current model": "Current model", "Public recovery": "Court-data recovery",
         "Public timing": "Court-data timing", "Public recovery and timing": "Both",
         "Typical-MDL recovery for mass torts": "Typical-MDL recovery"}


def coverage_bars(firms: list[tuple[str, float, list[tuple[str, float, bool]]]], width: float) -> Drawing:
    """Coverage ratio under each scenario, per firm, against the covenant minimum.

    firms: (name, minimum ratio, [(scenario, ratio, breached)]).
    """
    left, right, bar_h, gap = 150, 40, 8, 14
    rows = sum(len(f[2]) for f in firms)
    height = 30 + rows * (bar_h + 2) + gap * len(firms)
    top = max([r for f in firms for _, r, _ in f[2]] + [f[1] for f in firms]) * 1.1
    plot_w = width - left - right
    x = lambda v: left + v / top * plot_w  # noqa: E731
    d = Drawing(width, height)
    yy = height - 14
    for name, minimum, results in firms:
        _text(d, 0, yy, name, 7.5, bold=True)
        yy -= 4
        start = yy
        for scenario, ratio, breached in results:
            yy -= bar_h + 2
            _text(d, 10, yy + 1.5, SHORT.get(scenario, scenario), 7)
            color = MODEL if breached else (GREY if scenario == "Current model" else PUBLIC)
            d.add(Rect(left, yy, x(ratio) - left, bar_h, fillColor=color, strokeColor=None))
            _text(d, x(ratio) + 3, yy + 1.5, f"{ratio:.2f}x", 6.5)
        d.add(Line(x(minimum), yy - 2, x(minimum), start + 2, strokeColor=MODEL, strokeWidth=1,
                   strokeDashArray=[3, 2]))
        yy -= gap
    _text(d, left, 2, "Coverage ratio (counted collateral / loan). Dashed line: covenant minimum.", 6.5,
          color=GREY)
    return d
