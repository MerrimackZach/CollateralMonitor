import { getAging } from "../api";
import { formatMoney, label } from "../format";
import type { CompareHandler, ExplainHandler } from "../types";
import { useFirmData } from "../useFirmData";

// Earliest to furthest along. Darker blue means closer to a payout.
const STAGES = ["filed", "discovery", "settlement_talks"];

export function Aging({
  firmId,
  onCompare,
  onExplain,
}: {
  firmId: number;
  onCompare?: CompareHandler;
  onExplain?: ExplainHandler;
}) {
  const { data, error, loading } = useFirmData(getAging, firmId);

  if (error) return <p className="error">Could not load aging: {error}</p>;
  if (loading || data === null) return <p>Loading…</p>;

  const max = Math.max(1, ...data.buckets.map((b) => b.case_count));

  return (
    <section>
      <h3>Case aging</h3>
      {data.case_count === 0 ? (
        <p>No cases yet.</p>
      ) : (
        <>
          <p className="muted">
            Years since filing, as of {data.as_of}. Old cases still at an early
            stage are the ones to question first. Age counts from the filing
            date, not from when a case reached its current stage.
          </p>
          <div className="legend">
            {STAGES.map((s) => (
              <span key={s} className="legend-item">
                <span className={`swatch seg ${s}`} />
                {label(s)}
              </span>
            ))}
          </div>

          {data.buckets.map((b) => (
            <div className="bar-row aging-row" key={b.label}>
              <div className="bar-name">{b.label}</div>
              <div className="bar-track stack">
                {STAGES.map((s) => {
                  const count = b.by_stage[s] ?? 0;
                  return count > 0 ? (
                    <div
                      key={s}
                      className={`seg ${s}`}
                      style={{ width: `${(count / max) * 100}%` }}
                      title={`${count} ${label(s).toLowerCase()}`}
                    />
                  ) : null;
                })}
              </div>
              <div className="bar-value">
                {b.case_count} cases
                <span className="muted"> · {formatMoney(b.present_value)}</span>
              </div>
            </div>
          ))}

          <h4>Oldest cases</h4>
          <table className="table">
            <thead>
              <tr>
                <th>#</th>
                <th>Type</th>
                <th>Stage</th>
                <th>State</th>
                <th>Filed</th>
                <th className="num">Years open</th>
                <th className="num">Present value</th>
                {(onCompare || onExplain) && <th />}
              </tr>
            </thead>
            <tbody>
              {data.oldest_cases.map((c) => (
                <tr key={c.rank}>
                  <td>{c.rank}</td>
                  <td>{label(c.case_type)}</td>
                  <td>{label(c.stage)}</td>
                  <td>{c.jurisdiction}</td>
                  <td>{c.filed_date}</td>
                  <td className="num">{c.age_years.toFixed(1)}</td>
                  <td className="num">{formatMoney(c.present_value)}</td>
                  {(onCompare || onExplain) && (
                    <td className="row-btns">
                      {onExplain && (
                        <button className="cmp-row-btn" onClick={() => onExplain(c.case_id, `oldest case #${c.rank}`)}>
                          Explain
                        </button>
                      )}
                      {onCompare && (
                        <button className="cmp-row-btn" onClick={() => onCompare(c, `oldest case #${c.rank}`)}>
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