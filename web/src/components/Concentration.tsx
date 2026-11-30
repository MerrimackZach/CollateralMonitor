import { getConcentration } from "../api";
import { formatMoney, formatPercent, label } from "../format";
import { useFirmData } from "../useFirmData";
import { ShareBars } from "./ShareBars";

// These mirror the lending rules seeded in the database (the API does not
// expose them yet), so they are the nominal limits, not read live.
const SINGLE_CASE_CAP = 0.1;
const CASE_TYPE_CAP = 0.6;
const JURISDICTION_CAP = 0.25;

export function Concentration({ firmId }: { firmId: number }) {
  const { data, error, loading } = useFirmData(getConcentration, firmId);

  if (error) {
    return <p className="error">Could not load concentration: {error}</p>;
  }
  if (loading || data === null) return <p>Loading…</p>;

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
          <div className="charts">
            <ShareBars
              title="By case type"
              groups={data.by_case_type}
              cap={CASE_TYPE_CAP}
            />
            <ShareBars
              title="By jurisdiction"
              groups={data.by_jurisdiction}
              cap={JURISDICTION_CAP}
            />
          </div>

          <h4>Largest cases</h4>
          <p className="muted">
            ▲ marks a case above the {formatPercent(SINGLE_CASE_CAP)} single-case
            cap.
          </p>
          <table className="table">
            <thead>
              <tr>
                <th>#</th>
                <th>Type</th>
                <th>Stage</th>
                <th>State</th>
                <th className="num">Present value</th>
                <th className="num">Share</th>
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
                    {c.share > SINGLE_CASE_CAP ? " ▲" : ""}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </section>
  );
}