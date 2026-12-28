import { getConcentration } from "../api";
import { formatMoney, formatPercent, label } from "../format";
import type { CompareHandler, ExplainHandler } from "../types";
import { useFirmData } from "../useFirmData";
import { ShareBars } from "./ShareBars";

// The caps and the over-cap flags come from the API, which reads the limits
// stored for the firm's credit facility.
export function Concentration({
  firmId,
  onCompare,
  onExplain,
}: {
  firmId: number;
  onCompare?: CompareHandler;
  onExplain?: ExplainHandler;
}) {
  const { data, error, loading } = useFirmData(getConcentration, firmId);

  if (error) {
    return <p className="error">Could not load concentration: {error}</p>;
  }
  if (loading || data === null) return <p>Loading…</p>;

  const singleCap = data.limits?.single_case ?? null;

  return (
    <section>
      <h3>Composition and concentration</h3>
      {data.top_cases.length === 0 ? (
        <p>No cases yet.</p>
      ) : (
        <>
          <p className="muted">
            Shares of the firm's total present value. The same dollars appear in
            every chart below, so shares from different charts overlap and
            should not be added together.
          </p>
          {data.limits === null && (
            <p className="muted">
              This firm has no credit facility, so no concentration caps apply.
            </p>
          )}
          <div className="charts">
            <ShareBars title="By case type" groups={data.by_case_type} />
            <ShareBars title="By jurisdiction" groups={data.by_jurisdiction} />
          </div>

          <h4>Largest cases</h4>
          {singleCap !== null && (
            <p className="muted">
              ▲ marks a case above the {formatPercent(singleCap)} single-case
              cap.
            </p>
          )}
          <table className="table">
            <thead>
              <tr>
                <th>#</th>
                <th>Type</th>
                <th>Stage</th>
                <th>State</th>
                <th className="num">Present value</th>
                <th className="num">Share</th>
                {(onCompare || onExplain) && <th />}
              </tr>
            </thead>
            <tbody>
              {data.top_cases.map((c) => (
                <tr key={c.rank}>
                  <td>{c.rank}</td>
                  <td>{label(c.case_type)}</td>
                  <td>{label(c.stage)}</td>
                  <td>{c.jurisdiction}</td>
                  <td className="num">{formatMoney(c.present_value)}</td>
                  <td className="num">
                    {formatPercent(c.share)}
                    {c.over_cap ? " ▲" : ""}
                  </td>
                  {(onCompare || onExplain) && (
                    <td className="row-btns">
                      {onExplain && (
                        <button className="cmp-row-btn" onClick={() => onExplain(c.case_id, `largest case #${c.rank}`)}>
                          Explain
                        </button>
                      )}
                      {onCompare && (
                        <button className="cmp-row-btn" onClick={() => onCompare(c, `largest case #${c.rank}`)}>
                          Compare
                        </button>
                      )}
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </section>
  );
}