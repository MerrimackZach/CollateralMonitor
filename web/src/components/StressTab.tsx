import { getSensitivity, getStressTests } from "../api";
import { SYMBOL } from "../covenantWords";
import { formatCompact, formatMoney, formatPercent, formatRatio } from "../format";
import type { SensitivityReport, StressResult } from "../types";
import { useFirmData } from "../useFirmData";
import { Tornado, type TornadoRow } from "./Tornado";

// The Stress sub-tab (docs/stress_tests.md): named scenarios, then one-at-a-time sensitivity as
// two tornado charts. Every number comes from the API; this only lays it out.

function signed(v: string): string {
  const n = Number(v); // display only
  if (n === 0) return "–";
  return `${n > 0 ? "+" : "−"}${formatMoney(String(Math.abs(n)))}`;
}

function ScenarioRow({ r, today }: { r: StressResult; today?: boolean }) {
  const short = Number(r.shortfall) > 0;
  return (
    <tr className={today ? "stress-today" : undefined}>
      <td>
        <strong>{r.name}</strong>
        <div className="muted stress-desc">{r.description}</div>
      </td>
      <td className="num">{formatMoney(r.borrowing_base)}</td>
      <td className="num">{today ? "" : signed(r.borrowing_base_change)}</td>
      <td className="num">{short ? formatMoney(r.shortfall) : "–"}</td>
      <td className="num">{formatRatio(r.coverage_ratio)}</td>
      <td className={`lr-level ${r.covenant_level}`}>
        {SYMBOL[r.covenant_level]} {r.covenant_level}
      </td>
    </tr>
  );
}

function bbRows(s: SensitivityReport): TornadoRow[] {
  return s.swings.map((w) => ({
    key: w.key,
    label: w.name,
    worse: Number(w.worse.borrowing_base),
    better: Number(w.better.borrowing_base),
    worseLabel: w.worse_label,
    betterLabel: w.better_label,
  }));
}

function breachRows(s: SensitivityReport): TornadoRow[] {
  return [...s.swings]
    .sort((a, b) => (b.breach_swing ?? 0) - (a.breach_swing ?? 0)) // widest breach swing first
    .map((w) => ({
      key: w.key,
      label: w.name,
      worse: w.worse.breach_probability ?? 0,
      better: w.better.breach_probability ?? 0,
      worseLabel: w.worse_label,
      betterLabel: w.better_label,
    }));
}

function Sensitivity({ firmId }: { firmId: number }) {
  const { data, error, loading } = useFirmData(getSensitivity, firmId);
  if (error) return <p className="error">Could not load the sensitivity: {error}</p>;
  if (loading || data === null) return <p>Running the sensitivity (9 simulations)…</p>;
  const today = data.today;

  return (
    <section>
      <h3>Which input matters most</h3>
      <p className="muted">
        Each input moves one notch worse (coral) and one notch better (blue), with everything else at today's value.
        The widest bar is the input that most needs to be right. {data.note}
      </p>

      <h4>Borrowing base</h4>
      <Tornado
        rows={bbRows(data)}
        today={Number(today.borrowing_base)}
        format={(v) => `$${formatCompact(v)}`}
        ariaLabel={`Borrowing base under each input's worse and better notch; today ${formatMoney(today.borrowing_base)}`}
      />

      {today.breach_probability !== null && (
        <>
          <h4>Breach chance</h4>
          <Tornado
            rows={breachRows(data)}
            today={today.breach_probability}
            format={(v) => formatPercent(v)}
            ariaLabel={`Simulated breach chance under each input's worse and better notch; today ${formatPercent(today.breach_probability)}`}
          />
          <p className="muted">
            Advance rates move the borrowing base but never the breach chance: the coverage covenant is measured
            before advance rates. Correlation does the opposite: it changes how cases move together, not what any
            case is worth.
          </p>
        </>
      )}

      <details className="details">
        <summary>The numbers behind the charts</summary>
        <table className="table">
          <thead>
            <tr>
              <th>Input</th>
              <th>Worse</th>
              <th className="num">Borrowing base</th>
              <th className="num">Breach chance</th>
              <th>Better</th>
              <th className="num">Borrowing base</th>
              <th className="num">Breach chance</th>
            </tr>
          </thead>
          <tbody>
            {data.swings.map((w) => (
              <tr key={w.key}>
                <td>{w.name}</td>
                <td className="muted">{w.worse_label}</td>
                <td className="num">{formatMoney(w.worse.borrowing_base)}</td>
                <td className="num">{w.worse.breach_probability === null ? "–" : formatPercent(w.worse.breach_probability)}</td>
                <td className="muted">{w.better_label}</td>
                <td className="num">{formatMoney(w.better.borrowing_base)}</td>
                <td className="num">{w.better.breach_probability === null ? "–" : formatPercent(w.better.breach_probability)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </section>
  );
}

export function StressTab({ firmId }: { firmId: number }) {
  const { data, error, loading } = useFirmData(getStressTests, firmId);

  return (
    <>
      <section>
        <h3>Stress tests</h3>
        {error ? (
          <p className="error">Could not load the stress tests: {error}</p>
        ) : loading || data === null ? (
          <p>Loading the stress tests…</p>
        ) : (
          <>
            <p className="muted">
              What the loan of {formatMoney(data.outstanding)} looks like if specific things go wrong (assumptions
              version {data.version}). A lost case is worth nothing, and the concentration caps are worked out again on
              what is left. {data.note}
            </p>
            <div className="table-scroll">
              <table className="table stress-table">
                <thead>
                  <tr>
                    <th>Scenario</th>
                    <th className="num">Borrowing base</th>
                    <th className="num">Change</th>
                    <th className="num">Loan over base</th>
                    <th className="num">Coverage</th>
                    <th>Covenants</th>
                  </tr>
                </thead>
                <tbody>
                  <ScenarioRow r={data.today} today />
                  {data.scenarios.map((r) => (
                    <ScenarioRow key={r.key} r={r} />
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </section>
      <Sensitivity firmId={firmId} />
    </>
  );
}
