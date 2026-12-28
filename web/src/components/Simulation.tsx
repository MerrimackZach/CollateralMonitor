import { useState } from "react";
import { getSimulation } from "../api";
import {
  formatDollars,
  formatMoney,
  formatPercent,
  formatRange,
} from "../format";
import type { ProbabilityInterval, SimulationRun } from "../types";
import { useFirmData } from "../useFirmData";
import { Histogram } from "./Histogram";
import { RangeBars } from "./RangeBars";
import { StatCard } from "./StatCard";

type SettingKey = "independent" | "moderate" | "high";

const KEYS: SettingKey[] = ["independent", "moderate", "high"];

const SETTINGS: Record<
  SettingKey,
  { label: string; blurb: string; params: Record<string, number> }
> = {
  independent: {
    label: "Independent",
    blurb: "Every case wins or loses on its own.",
    params: {},
  },
  moderate: {
    label: "Moderate",
    blurb:
      "Cases of the same type tend to win or lose together (mass torts 0.30, class actions 0.20).",
    params: { mass_tort_correlation: 0.3, class_action_correlation: 0.2 },
  },
  high: {
    label: "High",
    blurb:
      "Cases of the same type move closely together (mass torts 0.60, class actions 0.40).",
    params: { mass_tort_correlation: 0.6, class_action_correlation: 0.4 },
  },
};

type Mode = "point" | "ranges";
type Runs = Record<SettingKey, SimulationRun>;

// One request per setting and mode, loaded together so switching either toggle is instant.
// Defined once at module level so the data hook sees the same function each render.
async function loadAll(firmId: number): Promise<Record<Mode, Runs>> {
  const load = async (extra: Record<string, number>): Promise<Runs> => {
    const runs = await Promise.all(
      KEYS.map((key) => getSimulation(firmId, { ...SETTINGS[key].params, ...extra })),
    );
    return { independent: runs[0], moderate: runs[1], high: runs[2] };
  };
  const [point, ranges] = await Promise.all([load({}), load({ ranges: 1 })]);
  return { point, ranges };
}

// "about 6.5", "none", "fewer than 0.1": a probability as a count out of 100.
function phrase(p: number): string {
  const v = p * 100;
  if (v === 0) return "none";
  if (v < 0.1) return "fewer than 0.1";
  return `about ${v < 10 ? v.toFixed(1) : Math.round(v)}`;
}

// The note under a probability card: the API's 95% range, then what the
// probability measures. With no loan there is no range to show.
function rangeNote(
  interval: ProbabilityInterval | null,
  meaning: string,
): string {
  return interval === null
    ? meaning
    : `95% range ${formatRange(interval)}; ${meaning}`;
}

// The three band widths come from the API (outcome_bands); this only draws them.
function OutcomeBar({ run }: { run: SimulationRun }) {
  const bands = run.outcome_bands;
  const parts = [
    {
      key: "above",
      symbol: "✓",
      text: "Above the covenant line",
      p: bands.above_line,
    },
    {
      key: "between",
      symbol: "!",
      text: "Below the covenant line, above the loan",
      p: bands.between,
    },
    {
      key: "below",
      symbol: "✕",
      text: "Below the loan balance",
      p: bands.below_loan,
    },
  ];

  return (
    <div>
      <div
        className="outcome"
        role="img"
        aria-label={parts
          .map((part) => `${formatPercent(part.p)} ${part.text.toLowerCase()}`)
          .join(", ")}
      >
        {parts.map((part) =>
          part.p > 0 ? (
            <div
              key={part.key}
              className={`outcome-seg ${part.key}`}
              style={{ width: `${part.p * 100}%` }}
              title={`${part.text}: ${formatPercent(part.p)}`}
            />
          ) : null,
        )}
      </div>
      <ul className="outcome-legend">
        {parts.map((part) => (
          <li key={part.key}>
            <span className={`swatch outcome-seg ${part.key}`} /> {part.symbol}{" "}
            {part.text}: {formatPercent(part.p)}
          </li>
        ))}
      </ul>
    </div>
  );
}

export function Simulation({ firmId }: { firmId: number }) {
  const [setting, setSetting] = useState<SettingKey>("moderate");
  const [mode, setMode] = useState<Mode>("point");
  const { data, error, loading } = useFirmData(loadAll, firmId);

  if (error) {
    return <p className="error">Could not run the simulation: {error}</p>;
  }
  if (loading || data === null) return <p>Loading…</p>;

  const runs = data[mode];
  const run = runs[setting];
  const pointRun = data.point[setting];
  const n = run.n_scenarios;
  const hasLoan = run.outstanding_balance > 0;

  return (
    <section>
      <h3>Simulated risk</h3>
      <p className="muted">
        Each simulated future gives every case a random win or loss and a random
        resolution time. Correlation settings are illustrative assumptions.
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
      <div className="toggle" role="group" aria-label="Assumptions">
        {(["point", "ranges"] as const).map((m) => (
          <button
            key={m}
            type="button"
            className={m === mode ? "toggle-btn active" : "toggle-btn"}
            aria-pressed={m === mode}
            onClick={() => setMode(m)}
          >
            {m === "point" ? "Table values" : "With assumption ranges"}
          </button>
        ))}
      </div>
      <p className="muted">
        {mode === "point"
          ? "Every future uses the assumption table's win chances and durations exactly."
          : `The table's values are estimates too: each future first draws its own win chance for every case type and stage (as if each rested on ${run.ranges?.win_concentration ?? 10} cases of evidence) and a duration multiplier, shared by every case in that cell. Each case's own luck is the same as with table values.`}
      </p>

      {hasLoan ? (
        <>
          <p className="headline">
            Out of 100 simulated futures,{" "}
            {phrase(run.exact_breach_probability)} end below the covenant
            line and {phrase(run.shortfall_probability)} end below the loan
            balance.
            {mode === "ranges" &&
              ` With table values it is ${phrase(pointRun.exact_breach_probability)} below the line.`}
          </p>
          <OutcomeBar run={run} />
        </>
      ) : (
        <p className="headline">
          Nothing is outstanding, so there is no loan or covenant to test.
        </p>
      )}

      <h4>How the range changes with correlation</h4>
      <RangeBars
        rows={KEYS.map((key) => ({
          key,
          label: SETTINGS[key].label,
          run: runs[key],
        }))}
        selected={setting}
      />

      <details className="details">
        <summary>Full distribution of outcomes</summary>
        <Histogram run={run} />
      </details>

      <details className="details">
        <summary>The numbers</summary>
        <div className="cards">
          <StatCard
            label="Simulated mean"
            value={formatDollars(run.mean)}
            note={`Phase 2 value ${formatMoney(run.phase2_present_value)}`}
          />
          <StatCard
            label="P10 (bad but plausible)"
            value={formatDollars(run.p10)}
            note="1 in 10 runs ended below this"
          />
          <StatCard
            label="P50 (typical)"
            value={formatDollars(run.p50)}
            note="half of runs ended below this"
          />
          <StatCard
            label="P90 (good)"
            value={formatDollars(run.p90)}
            note="1 in 10 runs ended above this"
          />
          <StatCard
            label="Shortfall probability"
            value={formatPercent(run.shortfall_probability)}
            note={rangeNote(
              run.shortfall_interval,
              `worth less than the ${formatDollars(run.outstanding_balance)} loan`,
            )}
          />
          <StatCard
            label="Covenant breach probability"
            value={formatPercent(run.exact_breach_probability)}
            note={rangeNote(
              run.exact_breach_interval,
              `after concentration caps; ${formatPercent(run.covenant_breach_probability)} before caps`,
            )}
          />
        </div>
      </details>

      <p className="muted">
        Based on {n.toLocaleString()} simulated futures per setting (seed{" "}
        {run.seed}). A run with a different seed gives slightly different
        probabilities; the 95% range shows how far that sampling noise could
        move each one. The covenant figure counts collateral the way the loan
        does: eligibility and the concentration caps are applied inside every
        simulated future. The before-caps figure compares raw value with the
        line, for comparison.
      </p>
    </section>
  );
}