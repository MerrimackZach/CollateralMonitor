import { getCovenantStatus } from "../api";
import {
  formatCompact,
  formatMoney,
  formatPercent,
  formatRange,
  formatRatio,
} from "../format";
import type { Check, CheckKey, CovenantStatus, Level } from "../types";
import { useFirmData } from "../useFirmData";

// Every number and every level comes from the API's /covenant-status reply.
// This component only chooses the words and symbols.

const SYMBOL: Record<Level, string> = { ok: "✓", watch: "!", breach: "✕" };
const HEADLINE: Record<Level, string> = {
  ok: "All covenants are met",
  watch: "Covenants are met, with warning signs",
  breach: "Action needed: a lending test is failing",
};
const NAME: Record<CheckKey, string> = {
  coverage: "Coverage covenant",
  cushion: "Cushion before a breach",
  borrowing_base: "Borrowing base",
  simulated_breach: "Simulated breach risk",
};

// One sentence explaining a check, built from the reply's numbers.
function describe(check: Check, s: CovenantStatus): string {
  switch (check.key) {
    case "coverage":
      return s.coverage_ratio === null
        ? "Nothing is outstanding, so there is nothing to test."
        : `${formatRatio(s.coverage_ratio)} against a ${formatRatio(s.min_coverage_ratio)} minimum.`;

    case "cushion": {
      if (s.cushion === null) return "";
      const amount = Number(s.cushion.amount); // display only
      return amount >= 0
        ? `Counted collateral could fall by ${formatCompact(amount)} (${formatPercent(s.cushion.share)}) before the covenant is breached.`
        : `Counted collateral is ${formatCompact(-amount)} short of the covenant line.`;
    }

    case "borrowing_base":
      return check.level === "breach"
        ? `The balance of ${formatMoney(s.outstanding)} is ${formatMoney(s.borrowing_base_deficiency)} over the ${formatMoney(s.borrowing_base)} borrowing base.`
        : `The balance of ${formatMoney(s.outstanding)} is within the ${formatMoney(s.borrowing_base)} borrowing base, with ${formatMoney(s.available_credit)} of credit still available.`;

    case "simulated_breach": {
      if (s.simulation === null) return "";
      const p = s.simulation.breach_probability;
      const n = s.simulation.n_scenarios.toLocaleString();
      const range = s.simulation.breach_interval;
      return (
        (p === 0
          ? `None of ${n} simulated futures`
          : `About ${(p * 100).toFixed(1)}% of ${n} simulated futures`) +
        " (moderate correlation) end below the covenant line" +
        (range === null
          ? "."
          : `; allowing for sampling noise, the true share is likely ${formatRange(range)}.`) +
        " This is a floor, because it ignores the concentration caps."
      );
    }
  }
}

export function CovenantAlerts({ firmId }: { firmId: number }) {
  const { data, error, loading } = useFirmData(getCovenantStatus, firmId);

  if (error) {
    return <p className="error">Could not load covenant status: {error}</p>;
  }
  if (loading || data === null) return <p>Loading…</p>;

  const flagged = data.checks
    .filter((c) => c.level !== "ok")
    .map((c) => NAME[c.key]);

  return (
    <section>
      <h3>Covenant status</h3>
      <div className={`alert-banner ${data.level}`} role="status">
        <strong>
          {SYMBOL[data.level]} {HEADLINE[data.level]}
        </strong>
        {flagged.length > 0 && <span> ({flagged.join(", ")})</span>}
      </div>
      <ul className="alert-list">
        {data.checks.map((c) => (
          <li key={c.key} className={`alert-row ${c.level}`}>
            <span className="alert-symbol">{SYMBOL[c.level]}</span>
            <div>
              <div className="alert-name">{NAME[c.key]}</div>
              <div className="muted">{describe(c, data)}</div>
            </div>
          </li>
        ))}
      </ul>
      <p className="muted">
        Warnings are dashboard settings, not lender rules: one appears when
        less than {formatPercent(data.thresholds.watch_cushion_share)} of
        counted collateral stands between the firm and a coverage breach, or
        when simulated breach risk reaches{" "}
        {formatPercent(data.thresholds.watch_breach_probability)}.
      </p>
    </section>
  );
}
