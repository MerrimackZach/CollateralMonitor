import { useState } from "react";
import { getSimulation } from "../api";
import {
  formatCompact,
  formatDollars,
  formatMoney,
  formatPercent,
} from "../format";
import type { SimulationRun } from "../types";
import { useFirmData } from "../useFirmData";
import { StatCard } from "./StatCard";

type SettingKey = "independent" | "moderate" | "high";

interface Setting {
  label: string;
  blurb: string;
  load: (firmId: number) => Promise<SimulationRun>;
}

// Defined once at module level, so each loader keeps the same identity
// between renders (the data hook depends on that).
const SETTINGS: Record<SettingKey, Setting> = {
  independent: {
    label: "Independent",
    blurb: "Every case wins or loses on its own.",
    load: (id) => getSimulation(id, {}),
  },
  moderate: {
    label: "Moderate",
    blurb:
      "Cases of the same type tend to win or lose together (mass torts 0.30, class actions 0.20).",
    load: (id) =>
      getSimulation(id, {
        mass_tort_correlation: 0.3,
        class_action_correlation: 0.2,
      }),
  },
  high: {
    label: "High",
    blurb:
      "Cases of the same type move closely together (mass torts 0.60, class actions 0.40).",
    load: (id) =>
      getSimulation(id, {
        mass_tort_correlation: 0.6,
        class_action_correlation: 0.4,
      }),
  },
};

const KEYS: SettingKey[] = ["independent", "moderate", "high"];

// Chart geometry, in SVG units.
const W = 720;
const H = 300;
const M = { top: 56, right: 12, bottom: 34, left: 12 };

// Roughly a 95% margin of sampling error for a probability from n random runs.
function describeProbability(p: number, n: number): string {
  if (p === 0) return `none in ${n.toLocaleString()} runs`;
  if (p === 1) return `all ${n.toLocaleString()} runs`;
  const margin = 1.96 * Math.sqrt((p * (1 - p)) / n) * 100;
  return `${formatPercent(p)} (± ${margin.toFixed(1)} pts)`;
}

function Histogram({ run }: { run: SimulationRun }) {
  const edges = run.bin_edges;
  const counts = run.bin_counts;
  const markers = [run.outstanding_balance, run.covenant_line].filter(
    (v) => v > 0,
  );
  const lo = Math.min(edges[0], ...markers);
  const hi = Math.max(edges[edges.length - 1], ...markers);
  const span = hi - lo || 1;
  const plotW = W - M.left - M.right;
  const plotH = H - M.top - M.bottom;
  const baseline = M.top + plotH;
  const x = (v: number) => M.left + ((v - lo) / span) * plotW;
  const maxCount = Math.max(1, ...counts);
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => lo + f * span);

  // Put a marker's label on whichever side of its line has room.
  const side = (px: number) =>
    px > W - 160
      ? { anchor: "end" as const, dx: -5 }
      : { anchor: "start" as const, dx: 5 };

  const balanceX = x(run.outstanding_balance);
  const covenantX = x(run.covenant_line);
  const balanceSide = side(balanceX);
  const covenantSide = side(covenantX);
  const percentiles = [
    { name: "P10", value: run.p10 },
    { name: "P50", value: run.p50 },
    { name: "P90", value: run.p90 },
  ];

  return (
    <svg
      className="hist"
      viewBox={`0 0 ${W} ${H}`}
      role="img"
      aria-label={`Histogram of ${run.n_scenarios.toLocaleString()} simulated portfolio values`}
    >
      {counts.map((count, i) => {
        const left = x(edges[i]);
        const right = x(edges[i + 1]);
        const height = (count / maxCount) * plotH;
        const below = edges[i + 1] <= run.covenant_line;
        return (
          <rect
            key={i}
            x={left}
            y={baseline - height}
            width={Math.max(right - left - 1, 1)}
            height={height}
            className={below ? "hist-bar below" : "hist-bar"}
          >
            <title>
              {`${count.toLocaleString()} scenarios between ${formatCompact(edges[i])} and ${formatCompact(edges[i + 1])}`}
            </title>
          </rect>
        );
      })}

      <line
        className="hist-axis"
        x1={M.left}
        x2={W - M.right}
        y1={baseline}
        y2={baseline}
      />
      {ticks.map((t, i) => (
        <text
          key={i}
          className="hist-label"
          x={x(t)}
          y={baseline + 20}
          textAnchor={
            i === 0 ? "start" : i === ticks.length - 1 ? "end" : "middle"
          }
        >
          {formatCompact(t)}
        </text>
      ))}

      {percentiles.map((p) => (
        <g key={p.name}>
          <line
            className="hist-line-pct"
            x1={x(p.value)}
            x2={x(p.value)}
            y1={38}
            y2={baseline}
          />
          <text
            className="hist-label"
            x={x(p.value)}
            y={48}
            textAnchor="middle"
          >
            {p.name}
          </text>
        </g>
      ))}

      {run.outstanding_balance > 0 && (
        <g>
          <line
            className="hist-line-balance"
            x1={balanceX}
            x2={balanceX}
            y1={4}
            y2={baseline}
          />
          <text
            className="hist-label"
            x={balanceX}
            dx={balanceSide.dx}
            y={14}
            textAnchor={balanceSide.anchor}
          >
            {`Loan balance ${formatCompact(run.outstanding_balance)}`}
          </text>
        </g>
      )}

      {run.covenant_line > 0 && (
        <g>
          <line
            className="hist-line-covenant"
            x1={covenantX}
            x2={covenantX}
            y1={18}
            y2={baseline}
          />
          <text
            className="hist-label"
            x={covenantX}
            dx={covenantSide.dx}
            y={28}
            textAnchor={covenantSide.anchor}
          >
            {`${run.min_coverage_ratio.toFixed(2)}x covenant line ${formatCompact(run.covenant_line)}`}
          </text>
        </g>
      )}
    </svg>
  );
}

function SimulationView({
  firmId,
  setting,
}: {
  firmId: number;
  setting: SettingKey;
}) {
  const { data, error, loading } = useFirmData(SETTINGS[setting].load, firmId);

  if (error) {
    return <p className="error">Could not run the simulation: {error}</p>;
  }
  if (loading || data === null) return <p>Loading…</p>;

  const n = data.n_scenarios;
  return (
    <>
      <Histogram run={data} />
      <div className="cards">
        <StatCard
          label="Simulated mean"
          value={formatDollars(data.mean)}
          note={`Phase 2 value ${formatMoney(data.phase2_present_value)}`}
        />
        <StatCard
          label="P10 (bad but plausible)"
          value={formatDollars(data.p10)}
          note="1 in 10 runs ended below this"
        />
        <StatCard
          label="P50 (typical)"
          value={formatDollars(data.p50)}
          note="half of runs ended below this"
        />
        <StatCard
          label="P90 (good)"
          value={formatDollars(data.p90)}
          note="1 in 10 runs ended above this"
        />
        <StatCard
          label="Shortfall probability"
          value={describeProbability(data.shortfall_probability, n)}
          note={`worth less than the ${formatDollars(data.outstanding_balance)} loan`}
        />
        <StatCard
          label="Covenant breach probability"
          value={describeProbability(data.covenant_breach_probability, n)}
          note="at least this; before concentration caps"
        />
      </div>
      <p className="muted">
        Based on {n.toLocaleString()} simulated futures (seed {data.seed}). Small
        probabilities shift by a few tenths of a point between runs with
        different seeds. The breach figure compares raw simulated value to the
        covenant line, while the real covenant counts value after concentration
        caps, so the true figure is higher.
      </p>
    </>
  );
}

export function Simulation({ firmId }: { firmId: number }) {
  const [setting, setSetting] = useState<SettingKey>("moderate");

  return (
    <section>
      <h3>Simulated portfolio value</h3>
      <p className="muted">
        Each simulated future gives every case a random win or loss and a random
        resolution time. The bars count how many futures ended at each portfolio
        value, so a wider spread means more risk. Red bars are futures worth
        less than the covenant line. Correlation settings are illustrative
        assumptions.
      </p>
      <div className="toggle" role="group" aria-label="Correlation setting">
        {KEYS.map((key) => (
          <button
            key={key}
            type="button"
            className={key === setting ? "toggle-btn active" : "toggle-btn"}
            aria-pressed={key === setting}
            onClick={() => setSetting(key)}
          >
            {SETTINGS[key].label}
          </button>
        ))}
      </div>
      <p className="muted">{SETTINGS[setting].blurb}</p>
      <SimulationView
        key={`${firmId}-${setting}`}
        firmId={firmId}
        setting={setting}
      />
    </section>
  );
}