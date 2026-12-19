import { useEffect, useState } from "react";
import { getMdlTracker } from "../api";
import { formatMoney, formatPercent } from "../format";
import type { MdlTracker as Tracker, MdlTrackerRow } from "../types";
import type { PipelineView } from "../usePipeline";
import { UpdateNote } from "./UpdateNote";

const PLAN_URL = "https://github.com/MerrimackZach/CollateralMonitor/blob/main/docs/mdl_tracker_plan.md";
const LANES = ["Emerging", "Growing", "Mature", "Winding down"] as const;
const LANE_NOTES: Record<string, string> = {
  Emerging: "listed under 2 years",
  Growing: "pending up 10%+ a year",
  Mature: "steady, mostly pending",
  "Winding down": "pending falling or mostly gone",
};
const TICKER_SIZE = 10;
type SortKey = "pending" | "change" | "firm";

// CSS class for a trend label: the colour says how risk is moving.
const labelClass = (l: string) => `trk-label ${l.toLowerCase().replace(/ /g, "-")}`;
const laneClass = (l: string) => `trk-lane ${l.toLowerCase().replace(/ /g, "-")}`;
const pct = (v: number | null) => (v === null ? "n/a" : `${v >= 0 ? "+" : ""}${Math.round(v * 100)}%`);
const count = (v: number) => v.toLocaleString();
const signed = (v: number | null) => (v === null ? "n/a" : `${v >= 0 ? "+" : ""}${v.toLocaleString()}`);
const arrow = (v: number | null) => (v === null ? "" : v >= 0.1 ? "▲" : v <= -0.1 ? "▼" : "→");

// Pending cases at each report as a small line; gaps where the MDL wasn't listed yet.
function Sparkline({ series, label }: { series: (number | null)[]; label: string }) {
  const W = 84;
  const H = 22;
  const values = series.filter((v): v is number => v !== null);
  if (values.length < 2) return <span className="muted">-</span>;
  const lo = Math.min(...values);
  const hi = Math.max(...values);
  const x = (i: number) => (series.length === 1 ? 0 : (i / (series.length - 1)) * W);
  const y = (v: number) => (hi === lo ? H / 2 : H - 2 - ((v - lo) / (hi - lo)) * (H - 4));
  const segments: string[][] = [[]];
  series.forEach((v, i) => {
    if (v === null) segments.push([]);
    else segments[segments.length - 1].push(`${x(i).toFixed(1)},${y(v).toFixed(1)}`);
  });
  return (
    <svg width={W} height={H} className={`trk-spark ${labelClass(label)}`} aria-hidden="true">
      {segments
        .filter((s) => s.length > 1)
        .map((s, i) => (
          <polyline key={i} points={s.join(" ")} />
        ))}
    </svg>
  );
}

// The "MDL tracker" page (MDL tracker step 4): which MDLs are growing or winding down,
// by the rules in docs/mdl_tracker_plan.md, and how much of a firm's value sits in each.
// GET /public/mdl-tracker does every calculation; this page only arranges it.
// The firm comes from the picker in the top bar, shared with the Portfolios view.
export function MdlTracker({ firmId, pipeline }: { firmId: number | null; pipeline: PipelineView }) {
  const [data, setData] = useState<Tracker | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [sort, setSort] = useState<SortKey>("pending");
  const [onlyFirm, setOnlyFirm] = useState(false);
  const { notice, running, version } = pipeline; // version goes up after a refresh, to reload the table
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

  if (error) return <p className="error">Could not load the MDL tracker: {error}</p>;
  if (data === null) return <p>Loading…</p>;
  const loading = data.firm_id !== firmId; // showing the previous firm while the next loads

  const firmName = data.firm_name ?? "the firm";
  const rows = [...data.rows]
    .filter((r) => !onlyFirm || r.firm_cases > 0)
    .sort((a, b) =>
      sort === "pending"
        ? b.pending - a.pending
        : sort === "change"
          ? (b.change_pct ?? -Infinity) - (a.change_pct ?? -Infinity)
          : b.firm_share - a.firm_share,
    );
  const movers = [...data.rows]
    .filter((r) => r.change_pct !== null)
    .sort((a, b) => Math.abs(b.change_pct ?? 0) - Math.abs(a.change_pct ?? 0))
    .slice(0, TICKER_SIZE);
  const maxShare = Math.max(0.0001, ...data.rows.map((r) => r.firm_share));
  const holdings = Object.fromEntries(data.rows.filter((r) => r.firm_cases > 0).map((r) => [r.mdl, r.firm_share]));

  return (
    <section className="trk">
      {notice && !running && (
        <UpdateNote notice={notice} onDismiss={pipeline.dismiss} holdings={holdings} firmName={data.firm_name} />
      )}

      {movers.length > 0 && (
        <div className="trk-ticker" aria-label="Biggest movers">
          <div className="trk-ticker-track">
            {[...movers, ...movers].map((r, i) => (
              <span key={i} className="trk-tick">
                {r.mdl} {r.short_name}{" "}
                <b className={labelClass(r.label)}>
                  {arrow(r.change_pct)} {pct(r.change_pct)}
                </b>
              </span>
            ))}
          </div>
        </div>
      )}

      <div className="trk-tiles">
        <div className="trk-tile blue">
          <div className="trk-tile-label">MDLs tracked</div>
          <div className="trk-tile-value">{data.mdls_tracked}</div>
          <div className="trk-tile-note">500+ pending, or held by a demo firm</div>
        </div>
        <div className="trk-tile violet">
          <div className="trk-tile-label">Cases pending</div>
          <div className="trk-tile-value">{count(data.pending_total)}</div>
          <div className="trk-tile-note">in the tracked MDLs</div>
        </div>
        <div className="trk-tile orange">
          <div className="trk-tile-label">Change since {data.year_ago_report ?? "a year ago"}</div>
          <div className="trk-tile-value">{signed(data.change_total)}</div>
          <div className="trk-tile-note">net: new cases minus cases that left</div>
        </div>
        <div className="trk-tile aqua">
          <div className="trk-tile-label">{firmName} in MDLs</div>
          <div className="trk-tile-value">
            {data.firm_share_in_mdls === null ? "n/a" : formatPercent(data.firm_share_in_mdls)}
          </div>
          <div className="trk-tile-note">of its present value</div>
        </div>
      </div>

      <div className="trk-head">
        <h3>Docket tracker</h3>
        <div className="trk-controls">
          <label>
            Sort by{" "}
            <select value={sort} onChange={(e) => setSort(e.target.value as SortKey)}>
              <option value="pending">Cases pending</option>
              <option value="change">Change</option>
              <option value="firm">{firmName}'s share</option>
            </select>
          </label>
          <label className="cmp-check">
            <input type="checkbox" checked={onlyFirm} onChange={(e) => setOnlyFirm(e.target.checked)} />
            Only MDLs {firmName} holds
          </label>
        </div>
      </div>
      <table className={`table trk-table${loading ? " trk-loading" : ""}`}>
        <thead>
          <tr>
            <th>MDL</th>
            <th className="num">Pending</th>
            <th className="num">Change</th>
            <th>
            {data.report_dates[0]?.slice(0, 4)} to {data.latest_report.slice(0, 4)}
          </th>
            <th>Trend</th>
            <th>{firmName}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r: MdlTrackerRow) => (
            <tr key={r.mdl}>
              <td>
                <div>
                  {changed.includes(r.mdl) && (
                    <span className="trk-changed" title="Label or lane changed in the latest refresh" />
                  )}
                  {r.mdl} {r.short_name}
                </div>
                <div className="trk-sub">
                  {r.court ?? "court not profiled"} · recovery so far{" "}
                  {r.recovery === null ? "not profiled" : `${Math.round(r.recovery * 100)}%`}
                  {r.recovery !== null && r.recovery_cases !== null && r.recovery_cases < 30 ? " (few cases)" : ""}
                </div>
              </td>
              <td className="num">{count(r.pending)}</td>
              <td className={`num ${labelClass(r.label)}`}>
                {signed(r.change)}
                <div className="trk-sub">{pct(r.change_pct)}</div>
              </td>
              <td>
                <Sparkline series={r.series} label={r.label} />
              </td>
              <td>
                <span className={`trk-pill ${labelClass(r.label)}`}>{r.label}</span>
              </td>
              <td>
                {r.firm_cases === 0 ? (
                  <span className="muted">none</span>
                ) : (
                  <div className="trk-share" title={`${r.firm_cases} cases, ${formatMoney(r.firm_value)}`}>
                    <div className="trk-share-bar" style={{ width: `${(r.firm_share / maxShare) * 100}%` }} />
                    <span>{formatPercent(r.firm_share)}</span>
                  </div>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      <h3>Stage lanes</h3>
      <div className="trk-lanes">
        {LANES.map((lane) => (
          <div key={lane} className={laneClass(lane)}>
            <div className="trk-lane-name">{lane}</div>
            <div className="trk-lane-note">{LANE_NOTES[lane]}</div>
            {data.rows
              .filter((r) => r.lane === lane)
              .map((r) => (
                <span key={r.mdl} className={`trk-chip${r.firm_cases > 0 ? " held" : ""}`} title={r.litigation}>
                  {r.mdl} {r.short_name}
                </span>
              ))}
          </div>
        ))}
      </div>
      <p className="muted">
        Outlined chips are MDLs {firmName} holds cases in. Labels and lanes follow rules written before the
        code (<a href={PLAN_URL}>the plan</a>) and describe JPML pending counts only: a falling count can mean
        settlements, dismissals or cases sent back to their home courts. Recovery comes from federal court
        data, for MDLs with 500 or more cases there.
      </p>
    </section>
  );
}
