import { getBorrowingBase } from "../api";
import { formatMoney, formatRatio } from "../format";
import { useFirmData } from "../useFirmData";
import { StatCard } from "./StatCard";
import { StatusBadge } from "./StatusBadge";

export function Overview({ firmId }: { firmId: number }) {
  const { data, error, loading } = useFirmData(getBorrowingBase, firmId);

  if (error) {
    return <p className="error">Could not load the overview: {error}</p>;
  }
  if (loading || data === null) return <p>Loading…</p>;

  const overAdvanced = Number(data.borrowing_base_deficiency) > 0;

  return (
    <section>
      <h3>Overview</h3>
      <div className="badges">
        <StatusBadge
          ok={!data.coverage_breached}
          label={
            data.coverage_breached
              ? "Coverage covenant breached"
              : "Coverage covenant met"
          }
        />
        <StatusBadge
          ok={!overAdvanced}
          label={
            overAdvanced
              ? `Over-advanced by ${formatMoney(data.borrowing_base_deficiency)}`
              : "Within borrowing base"
          }
        />
      </div>
      <div className="cards">
        <StatCard
          label="Present value"
          value={formatMoney(data.total_present_value)}
          note="risk-weighted and discounted"
        />
        <StatCard
          label="Borrowing base"
          value={formatMoney(data.borrowing_base)}
          note={`${formatMoney(data.excluded_value)} excluded by caps`}
        />
        <StatCard
          label="Outstanding"
          value={formatMoney(data.outstanding)}
          note={`of a ${formatMoney(data.commitment)} commitment`}
        />
        <StatCard
          label="Available credit"
          value={formatMoney(data.available_credit)}
        />
        <StatCard
          label="Coverage ratio"
          value={formatRatio(data.coverage_ratio)}
          note={`minimum ${formatRatio(data.min_coverage_ratio)}`}
        />
      </div>
    </section>
  );
}