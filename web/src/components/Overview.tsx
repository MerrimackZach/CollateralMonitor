import { getBorrowingBase } from "../api";
import { formatMoney } from "../format";
import { useFirmData } from "../useFirmData";
import { StatCard } from "./StatCard";

// How the collateral's value becomes the borrowing base. Shown at the top of the Risk sub-tab;
// the borrowing base itself is in the key figures above the sub-tabs.
export function Overview({ firmId }: { firmId: number }) {
  const { data, error, loading } = useFirmData(getBorrowingBase, firmId);

  if (error) {
    return <p className="error">Could not load the collateral value: {error}</p>;
  }
  if (loading || data === null) return <p>Loading…</p>;

  return (
    <section>
      <h3>Collateral value</h3>
      <div className="cards">
        <StatCard label="Present value" value={formatMoney(data.total_present_value)} note="risk-weighted and discounted" />
        <StatCard label="Counted value" value={formatMoney(data.counted_value)} note="after concentration caps" />
        <StatCard label="Excluded by caps" value={formatMoney(data.excluded_value)} />
      </div>
    </section>
  );
}
