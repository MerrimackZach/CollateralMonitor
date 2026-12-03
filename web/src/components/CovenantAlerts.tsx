import { getBorrowingBase, getSimulation } from "../api";
import {
  formatCompact,
  formatMoney,
  formatPercent,
  formatRatio,
} from "../format";
import type { BorrowingBase, SimulationRun } from "../types";
import { useFirmData } from "../useFirmData";

type Level = "ok" | "watch" | "breach";

// Dashboard settings, not lender rules. They decide when something is
// called a warning.
const WATCH_CUSHION = 0.15; // warn when less than this share of counted collateral stands before a breach
const WATCH_BREACH_PROBABILITY = 0.05; // warn when simulated breach risk reaches this

const MODERATE = { mass_tort_correlation: 0.3, class_action_correlation: 0.2 };

interface Loaded {
  base: BorrowingBase;
  sim: SimulationRun;
}

// Defined once at module level so the data hook sees the same function each render.
async function load(firmId: number): Promise<Loaded> {
  const [base, sim] = await Promise.all([
    getBorrowingBase(firmId),
    getSimulation(firmId, MODERATE),
  ]);
  return { base, sim };
}

interface Check {
  name: string;
  level: Level;
  detail: string;
}

const SYMBOL: Record<Level, string> = { ok: "✓", watch: "!", breach: "✕" };
const SEVERITY: Record<Level, number> = { ok: 0, watch: 1, breach: 2 };
const HEADLINE: Record<Level, string> = {
  ok: "All covenants are met",
  watch: "Covenants are met, with warning signs",
  breach: "Action needed: a lending test is failing",
};

function buildChecks({ base, sim }: Loaded): Check[] {
  const outstanding = Number(base.outstanding);
  const counted = Number(base.counted_value);
  const covenantLine = Number(base.min_coverage_ratio) * outstanding;
  const hasLoan = outstanding > 0;
  const checks: Check[] = [];

  // 1. The coverage covenant.
  checks.push({
    name: "Coverage covenant",
    level: base.coverage_breached ? "breach" : "ok",
    detail: hasLoan
      ? `${formatRatio(base.coverage_ratio)} against a ${formatRatio(base.min_coverage_ratio)} minimum.`
      : "Nothing is outstanding, so there is nothing to test.",
  });

  // 2. How much counted collateral could be lost before that covenant breaks.
  if (hasLoan && counted > 0) {
    const cushion = counted - covenantLine;
    const share = cushion / counted;
    checks.push({
      name: "Cushion before a breach",
      level: base.coverage_breached
        ? "breach"
        : share < WATCH_CUSHION
          ? "watch"
          : "ok",
      detail:
        cushion >= 0
          ? `Counted collateral could fall by ${formatCompact(cushion)} (${formatPercent(share)}) before the covenant is breached.`
          : `Counted collateral is ${formatCompact(-cushion)} short of the covenant line.`,
    });
  }

  // 3. The borrowing base test.
  const deficiency = Number(base.borrowing_base_deficiency);
  checks.push({
    name: "Borrowing base",
    level: deficiency > 0 ? "breach" : "ok",
    detail:
      deficiency > 0
        ? `The balance of ${formatMoney(base.outstanding)} is ${formatMoney(base.borrowing_base_deficiency)} over the ${formatMoney(base.borrowing_base)} borrowing base.`
        : `The balance of ${formatMoney(base.outstanding)} is within the ${formatMoney(base.borrowing_base)} borrowing base, with ${formatMoney(base.available_credit)} of credit still available.`,
  });

  // 4. What the simulation says about the future.
  if (hasLoan) {
    const p = sim.covenant_breach_probability;
    const n = sim.n_scenarios.toLocaleString();
    checks.push({
      name: "Simulated breach risk",
      level: p >= WATCH_BREACH_PROBABILITY ? "watch" : "ok",
      detail:
        (p === 0
          ? `None of ${n} simulated futures`
          : `About ${(p * 100).toFixed(1)}% of ${n} simulated futures`) +
        " (moderate correlation) end below the covenant line. This is a floor, because it ignores the concentration caps.",
    });
  }

  return checks;
}

export function CovenantAlerts({ firmId }: { firmId: number }) {
  const { data, error, loading } = useFirmData(load, firmId);

  if (error) {
    return <p className="error">Could not load covenant status: {error}</p>;
  }
  if (loading || data === null) return <p>Loading…</p>;

  const checks = buildChecks(data);
  const level = checks.reduce<Level>(
    (worst, c) => (SEVERITY[c.level] > SEVERITY[worst] ? c.level : worst),
    "ok",
  );
  const flagged = checks.filter((c) => c.level !== "ok").map((c) => c.name);

  return (
    <section>
      <h3>Covenant status</h3>
      <div className={`alert-banner ${level}`} role="status">
        <strong>
          {SYMBOL[level]} {HEADLINE[level]}
        </strong>
        {flagged.length > 0 && <span> ({flagged.join(", ")})</span>}
      </div>
      <ul className="alert-list">
        {checks.map((c) => (
          <li key={c.name} className={`alert-row ${c.level}`}>
            <span className="alert-symbol">{SYMBOL[c.level]}</span>
            <div>
              <div className="alert-name">{c.name}</div>
              <div className="muted">{c.detail}</div>
            </div>
          </li>
        ))}
      </ul>
      <p className="muted">
        Warnings are dashboard settings, not lender rules: one appears when
        less than {formatPercent(WATCH_CUSHION)} of counted collateral stands
        between the firm and a coverage breach, or when simulated breach risk
        reaches {formatPercent(WATCH_BREACH_PROBABILITY)}.
      </p>
    </section>
  );
}