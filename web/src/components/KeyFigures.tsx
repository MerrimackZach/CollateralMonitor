import { formatMoney, formatPercent, formatRatio } from "../format";
import type { CovenantStatus } from "../types";
import { StatCard } from "./StatCard";

// The five figures a lender checks first, always visible above the firm's sub-tabs.
// All from the /covenant-status reply FirmPanel already loaded; commitment from the firm's facility.
export function KeyFigures({ status, commitment }: { status: CovenantStatus; commitment: string }) {
  const short = Number(status.borrowing_base_deficiency) > 0; // display only
  const sim = status.simulation;
  return (
    <div className="cards key-figures">
      <StatCard label="Borrowing base" value={formatMoney(status.borrowing_base)} note="after advance rates and caps" />
      <StatCard label="Outstanding" value={formatMoney(status.outstanding)} note={`of a ${formatMoney(commitment)} commitment`} />
      <StatCard
        label="Available credit"
        value={formatMoney(status.available_credit)}
        note={short ? `loan is ${formatMoney(status.borrowing_base_deficiency)} over the base` : undefined}
      />
      <StatCard
        label="Coverage ratio"
        value={formatRatio(status.coverage_ratio)}
        note={`minimum ${formatRatio(status.min_coverage_ratio)}`}
      />
      <StatCard
        label="Breach chance"
        value={sim === null ? "–" : formatPercent(sim.exact_breach_probability)}
        note={sim === null ? "nothing outstanding" : "simulated, after caps"}
      />
    </div>
  );
}
