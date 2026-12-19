import { useEffect, useMemo, useState } from "react";
import type { PointerEvent, ReactNode } from "react";
import { getMdlTracker } from "../api";
import { formatMoney, formatPercent } from "../format";
import { fmtDate } from "../pipelineText";
import type { MdlTracker as Tracker, MdlTrackerRow } from "../types";
import type { PipelineView } from "../usePipeline";
import { UpdateNote } from "./UpdateNote";

// The "MDL tracker" page, laid out like a stock ticker: a scrolling tape of the biggest
// movers, a list of MDLs, and a quote page for the one you pick. Always dark, with a soft
// neon glow. GET /public/mdl-tracker does every calculation (rules in docs/mdl_tracker_plan.md);
// this page only arranges it. The firm comes from the picker in the top bar.

const PLAN_URL = "https://github.com/MerrimackZach/CollateralMonitor/blob/main/docs/mdl_tracker_plan.md";
const LANES = ["Emerging", "Growing", "Mature", "Winding down"] as const;
const LANE_NOTES: Record<string, string> = {
  Emerging: "listed under 2 years",
  Growing: "pending up 10%+ a year",
  Mature: "steady, mostly pending",
  "Winding down": "pending falling or mostly gone",
};
const TAPE_SIZE = 10;
type SortKey = "pending" | "change" | "firm";

// A trend label as a CSS class name: the colour says how risk is moving.
const tone = (label: string) => label.toLowerCase().replace(/ /g, "-");
const count = (v: number) => v.toLocaleString("en-US");
const pct = (v: number | null) => (v === null ? "n/a" : `${v >= 0 ? "+" : ""}${Math.round(v * 100)}%`);
const signed = (v: number | null) => (v === null ? "n/a" : `${v >= 0 ? "+" : ""}${count(v)}`);
const arrow = (v: number | null) => (v === null ? "" : v >= 0.1 ? "▲" : v <= -0.1 ? "▼" : "→");
const monthYear = (iso: string) =>
  new Date(`${iso}T12:00:00`).toLocaleDateString("en-US", { month: "short", year: "numeric" });

// ---------- the quote chart ----------

interface ChartProps {
  dates: string[];
  series: (number | null)[]; // pending at each report; null before the MDL was listed
  label: string;
  name: string;
}

// Pending cases at every report. Point at the chart to read any report's count.
function QuoteChart({ dates, series, label, name }: ChartProps) {
  const [hover, setHover] = useState<number | null>(null);
  const W = 560;
  const H = 210;
  const [left, right, top, bottom] = [8, 64, 14, 28];
  const known = series.flatMap((v, i) => (v === null ? [] : [{ i, v, t: Date.parse(`${dates[i]}T12:00:00`) }]));
  if (known.length < 2) return <p className="tkp-muted">Not enough reports to draw a chart yet.</p>;

  const t0 = Date.parse(`${dates[0]}T12:00:00`);
  const t1 = Date.parse(`${dates[dates.length - 1]}T12:00:00`);
  const values = known.map((p) => p.v);
  const hi = Math.max(...values);
  const lo = Math.min(...values);
  const pad = (hi - lo) * 0.12 || Math.max(1, hi * 0.05);
  const x = (t: number) => left + ((t - t0) / Math.max(1, t1 - t0)) * (W - left - right);
  const y = (v: number) => top + (1 - (v - (lo - pad)) / (hi - lo + 2 * pad)) * (H - top - bottom);

  // One line per unbroken run of reports.
  const runs: string[][] = [[]];
  series.forEach((v, i) => {
    if (v === null) runs.push([]);
    else runs[runs.length - 1].push(`${x(Date.parse(`${dates[i]}T12:00:00`)).toFixed(1)},${y(v).toFixed(1)}`);
  });
  const last = known[known.length - 1];
  const shown = known.find((p) => p.i === hover) ?? last;

  const pick = (e: PointerEvent<SVGSVGElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    const px = ((e.clientX - box.left) / box.width) * W;
    const nearest = known.reduce((a, b) => (Math.abs(x(b.t) - px) < Math.abs(x(a.t) - px) ? b : a));
    setHover(nearest.i);
  };

  return (
    <div className={`tkp-chart ${tone(label)}`}>
      <div className="tkp-chart-read" aria-live="polite">
        {fmtDate(dates[shown.i])}: <b>{count(shown.v)}</b> pending
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" onPointerMove={pick} onPointerLeave={() => setHover(null)}
        aria-label={`${name}: pending cases from ${fmtDate(dates[known[0].i])} to ${fmtDate(dates[last.i])}`}>
        {[hi, lo].map((v) => (
          <g key={v}>
            <line x1={left} x2={W - right} y1={y(v)} y2={y(v)} className="tkp-grid" />
            <text x={W - right + 8} y={y(v) + 4} className="tkp-axis">{count(v)}</text>
          </g>
        ))}
        {runs.filter((r) => r.length > 1).map((r, i) => (
          <polyline key={i} points={r.join(" ")} className="tkp-line" />
        ))}
        {hover !== null && <line x1={x(shown.t)} x2={x(shown.t)} y1={top} y2={H - bottom} className="tkp-cross" />}
        <circle cx={x(shown.t)} cy={y(shown.v)} r={4.5} className="tkp-dot" />
        <text x={left} y={H - 8} className="tkp-axis">{monthYear(dates[0])}</text>
        <text x={W - right} y={H - 8} className="tkp-axis" textAnchor="end">{monthYear(dates[dates.length - 1])}</text>
      </svg>
    </div>
  );
}

// ---------- one MDL's quote page ----------

function Quote({ row, data }: { row: MdlTrackerRow; data: Tracker }) {
  const firm = data.firm_name;
  const since = data.year_ago_report ? fmtDate(data.year_ago_report) : "a year ago";
  const facts: [string, ReactNode][] = [
    ["Trend", <span className={`trk-pill ${tone(row.label)}`}>{row.label}</span>],
    ["Stage", row.lane],
    ["Still pending", row.share_pending === null ? "n/a" : `${formatPercent(row.share_pending)} of all cases`],
    [
      "Recovery so far",
      row.recovery === null
        ? "not profiled"
        : `${Math.round(row.recovery * 100)}%${row.recovery_cases !== null && row.recovery_cases < 30 ? " (few cases)" : ""}`,
    ],
  ];
  return (
    <div className="tkp-quote">
      <div className="tkp-quote-id">MDL {row.mdl}{row.court ? ` · ${row.court}` : ""}</div>
      <h3 className="tkp-quote-name">{row.short_name}</h3>
      <div className="tkp-quote-full">{row.litigation}</div>
      <div className="tkp-price">
        <span className="tkp-big">{count(row.pending)}</span>
        <span className={`tkp-move ${tone(row.label)}`}>
          {row.change === null ? "new, no count a year ago" : `${arrow(row.change_pct)} ${signed(row.change)} (${pct(row.change_pct)})`}
        </span>
      </div>
      <div className="tkp-muted">cases pending{row.change === null ? "" : `, change since ${since}`}</div>

      <QuoteChart dates={data.report_dates} series={row.series} label={row.label} name={row.short_name} />

      <div className="tkp-facts">
        {facts.map(([name, value]) => (
          <div key={name} className="tkp-fact">
            <div className="tkp-muted">{name}</div>
            <div className="tkp-fact-value">{value}</div>
          </div>
        ))}
      </div>

      <div className={`tkp-exposure${row.firm_cases > 0 ? " held" : ""}`}>
        {data.firm_id === null ? (
          "Pick a firm in the top bar to see its exposure."
        ) : row.firm_cases > 0 ? (
          <>
            <b>{firm} holds {row.firm_cases} case{row.firm_cases === 1 ? "" : "s"} here</b>, worth{" "}
            {formatMoney(row.firm_value)}: {formatPercent(row.firm_share)} of its present value.
          </>
        ) : (
          `${firm} holds no cases in this MDL.`
        )}
      </div>
    </div>
  );
}

// ---------- the page ----------

export function MdlTracker({ firmId, pipeline }: { firmId: number | null; pipeline: PipelineView }) {
  const [data, setData] = useState<Tracker | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [sort, setSort] = useState<SortKey>("pending");
  const [lane, setLane] = useState<string | null>(null); // null: every lane
  const [onlyFirm, setOnlyFirm] = useState(false);
  const [picked, setPicked] = useState<string | null>(null);
  const { notice, running, version } = pipeline; // version goes up after a refresh, to reload
  const changed = notice?.changes.map((c) => c.mdl) ?? []; // MDLs the latest refresh relabelled

  useEffect(() => {
    let cancelled = false;
    getMdlTracker(firmId)
      .then((d) => {
        if (!cancelled) {
          setData(d);
          setError(null);
        }
      })
      .catch((e: Error) => {
        if (!cancelled) setError(e.message);
      });
    return () => {
      cancelled = true;
    };
  }, [firmId, version]);

  const rows = useMemo(
    () =>
      (data?.rows ?? [])
        .filter((r) => (lane === null || r.lane === lane) && (!onlyFirm || r.firm_cases > 0))
        .sort((a, b) =>
          sort === "pending"
            ? b.pending - a.pending
            : sort === "change"
              ? (b.change_pct ?? -Infinity) - (a.change_pct ?? -Infinity)
              : b.firm_share - a.firm_share || b.pending - a.pending,
        ),
    [data, lane, onlyFirm, sort],
  );

  if (error) return <p className="error">Could not load the MDL tracker: {error}</p>;
  if (data === null) return <p>Loading…</p>;
  const loading = data.firm_id !== firmId; // showing the previous firm while the next loads
  const firmName = data.firm_name ?? "the firm";
  const row = rows.find((r) => r.mdl === picked) ?? rows[0] ?? null; // keep the pick while it is still listed
  const movers = [...data.rows]
    .filter((r) => r.change_pct !== null)
    .sort((a, b) => Math.abs(b.change_pct ?? 0) - Math.abs(a.change_pct ?? 0))
    .slice(0, TAPE_SIZE);
  const holdings = Object.fromEntries(data.rows.filter((r) => r.firm_cases > 0).map((r) => [r.mdl, r.firm_share]));
  const stats: [string, string][] = [
    ["MDLs tracked", String(data.mdls_tracked)],
    ["Cases pending", count(data.pending_total)],
    [`Change since ${data.year_ago_report ? fmtDate(data.year_ago_report) : "a year ago"}`, signed(data.change_total)],
    [`${firmName} in MDLs`, data.firm_share_in_mdls === null ? "n/a" : `${formatPercent(data.firm_share_in_mdls)} of value`],
  ];

  return (
    <section className={`tkp${loading ? " tkp-loading" : ""}`}>
      {notice && !running && (
        <UpdateNote notice={notice} onDismiss={pipeline.dismiss} holdings={holdings} firmName={data.firm_name} />
      )}

      <div className="tkp-stats">
        <span className="tkp-muted">{fmtDate(data.latest_report)} JPML report</span>
        {stats.map(([name, value]) => (
          <span key={name} className="tkp-stat">
            <span className="tkp-muted">{name}</span> <b>{value}</b>
          </span>
        ))}
      </div>

      {movers.length > 0 && (
        <div className="tkp-tape" aria-label="Biggest movers in the last year">
          <div className="tkp-tape-track">
            {[...movers, ...movers].map((r, i) => (
              <span key={i} aria-hidden={i >= movers.length}>
                {r.mdl} {r.short_name} {count(r.pending)}{" "}
                <b className={`tkp-move ${tone(r.label)}`}>{arrow(r.change_pct)} {pct(r.change_pct)}</b>
              </span>
            ))}
          </div>
        </div>
      )}

      <div className="tkp-controls">
        <div className="tkp-lanes" role="group" aria-label="Stage lane">
          {[null, ...LANES].map((l) => (
            <button key={l ?? "all"} aria-pressed={lane === l} onClick={() => setLane(l)}
              title={l ? LANE_NOTES[l] : "Every stage"}>
              {l ?? "All"} <span className="tkp-muted">{data.rows.filter((r) => l === null || r.lane === l).length}</span>
            </button>
          ))}
        </div>
        <div className="tkp-controls-right">
          <label>
            Sort{" "}
            <select value={sort} onChange={(e) => setSort(e.target.value as SortKey)}>
              <option value="pending">Cases pending</option>
              <option value="change">Change</option>
              <option value="firm">{firmName}'s share</option>
            </select>
          </label>
          <label>
            <input type="checkbox" checked={onlyFirm} onChange={(e) => setOnlyFirm(e.target.checked)} /> Only{" "}
            {firmName}'s MDLs
          </label>
        </div>
      </div>
      {lane && <p className="tkp-muted tkp-lane-note">{lane}: {LANE_NOTES[lane]}</p>}

      {row === null ? (
        <p className="tkp-empty">No MDLs match. Try another stage, or show every firm's MDLs.</p>
      ) : (
        <div className="tkp-body">
          <div className="tkp-list">
            {rows.map((r) => (
              <button key={r.mdl} className="tkp-row" aria-pressed={r.mdl === row.mdl} onClick={() => setPicked(r.mdl)}>
                <span className="tkp-row-name">
                  {changed.includes(r.mdl) && <span className="trk-changed" title="Label or lane changed in the latest refresh" />}
                  {r.short_name}
                </span>
                <span className="tkp-row-num">{count(r.pending)}</span>
                <span className="tkp-muted">
                  MDL {r.mdl}
                  {r.firm_cases > 0 && <span className="tkp-held"> · {formatPercent(r.firm_share)}</span>}
                </span>
                <span className={`tkp-move ${tone(r.label)}`}>{arrow(r.change_pct)} {pct(r.change_pct)}</span>
              </button>
            ))}
          </div>
          <Quote row={row} data={data} />
        </div>
      )}

      <p className="tkp-muted tkp-foot">
        Violet percentages show {firmName}'s share of value in an MDL. Colors follow the trend label: red and orange
        mean pending is growing, green means it is falling. Labels and lanes follow rules written before the code
        (<a href={PLAN_URL}>the plan</a>) and describe JPML pending counts only: a falling count can mean settlements,
        dismissals or cases sent back to their home courts. Recovery comes from federal court data, for MDLs with 500
        or more cases there.
      </p>
    </section>
  );
}
