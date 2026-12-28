import { useEffect, useRef, useState } from "react";
import { getCaseExplanation } from "../api";
import { formatDollars, formatMoney, formatPercent, formatRatio } from "../format";
import type { CaseExplanation, LoanSide } from "../types";

// The per-case view: why one case is worth what it is (each step a multiplication you can check), and
// how much the firm's loan leans on it. GET /firms/{id}/cases/{case_id}/explain does every calculation.

function factor(f: string | null, key: string): string {
  if (f === null) return "";
  const n = Number(f); // display only
  return key === "recovery" || key === "fee_share" || key === "common_benefit"
    ? `× ${formatPercent(n).replace(".0%", "%")}`
    : `× ${n.toFixed(3)}`;
}

function signedMoney(v: string | null): string {
  if (v === null) return "n/a";
  const n = Number(v);
  return `${n >= 0 ? "+" : "−"}${formatMoney(String(Math.abs(n)))}`;
}

function chance(v: number | null): string {
  return v === null ? "n/a" : formatPercent(v);
}

function LoanTable({ w, wo }: { w: LoanSide; wo: LoanSide }) {
  const rows: [string, string, string][] = [
    ["Borrowing base", formatMoney(w.borrowing_base), formatMoney(wo.borrowing_base)],
    ["Counted value (after caps)", formatMoney(w.counted_value), formatMoney(wo.counted_value)],
    ["Loan over base", formatMoney(w.shortfall), formatMoney(wo.shortfall)],
    ["Coverage", formatRatio(w.coverage_ratio), formatRatio(wo.coverage_ratio)],
    ["P10 (bad but plausible)", w.p10 === null ? "n/a" : formatDollars(w.p10), wo.p10 === null ? "n/a" : formatDollars(wo.p10)],
    ["Simulated breach chance", chance(w.breach_probability), chance(wo.breach_probability)],
  ];
  return (
    <table className="table screen-table">
      <thead>
        <tr>
          <th>The loan</th>
          <th className="num">With this case</th>
          <th className="num">If it recovers nothing</th>
        </tr>
      </thead>
      <tbody>
        {rows.map(([name, a, b]) => (
          <tr key={name}>
            <td>{name}</td>
            <td className="num">{a}</td>
            <td className="num">{b}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Body({ e }: { e: CaseExplanation }) {
  const lean = e.breach_rise_if_lost;
  return (
    <>
      <p>
        Case <strong>{e.rank}</strong> of {e.case_count} by value: {formatMoney(e.present_value)},{" "}
        {formatPercent(e.share_of_firm)} of the firm's present value.
        {!e.eligible && " Its case type has no advance rate, so it counts for nothing in the borrowing base."}
      </p>

      <h4>Why it's worth {formatMoney(e.present_value)}</h4>
      <table className="table explain-steps">
        <tbody>
          {e.steps.map((s) => (
            <tr key={s.key}>
              <td>
                <strong>{s.label}</strong>
                <div className="muted stress-desc">{s.note}</div>
              </td>
              <td className="num explain-factor">{factor(s.factor, s.key)}</td>
              <td className="num">{formatMoney(s.value)}</td>
            </tr>
          ))}
        </tbody>
      </table>

      {e.with_case && e.without_case && (
        <>
          <h4>How much the loan leans on it</h4>
          <p className="muted">
            It adds {signedMoney(e.counted_value_added)} of counted value and {signedMoney(e.borrowing_base_added)} of
            borrowing base after the caps.
            {lean !== null &&
              ` If it recovered nothing, the simulated breach chance would ${lean >= 0 ? "rise" : "fall"} by ${(Math.abs(lean) * 100).toFixed(1)} points. `}
            The other cases keep exactly the same simulated futures, so the difference is this case alone.
          </p>
          <LoanTable w={e.with_case} wo={e.without_case} />
        </>
      )}
    </>
  );
}

export function CaseExplain({
  firmId,
  caseId,
  source,
  onClose,
}: {
  firmId: number;
  caseId: number;
  source: string; // e.g. "largest case #1"
  onClose: () => void;
}) {
  const [data, setData] = useState<CaseExplanation | null>(null);
  const [error, setError] = useState<string | null>(null);
  const top = useRef<HTMLElement>(null);

  useEffect(() => {
    let cancelled = false; // the panel is keyed by case, so a new case starts with empty state
    top.current?.scrollIntoView({ behavior: "smooth", block: "start" });
    getCaseExplanation(firmId, caseId)
      .then((d) => {
        if (!cancelled) setData(d);
      })
      .catch((e: Error) => {
        if (!cancelled) setError(e.message);
      });
    return () => {
      cancelled = true;
    };
  }, [firmId, caseId]);

  return (
    <section ref={top} className="card explain-panel" aria-label="Case explanation">
      <div className="explain-head">
        <h3>Explain: {source}</h3>
        <button type="button" className="cmp-row-btn" onClick={onClose}>
          Close
        </button>
      </div>
      {error ? (
        <p className="error">Could not explain the case: {error}</p>
      ) : data === null ? (
        <p>Working it out (two simulations)…</p>
      ) : (
        <Body e={data} />
      )}
    </section>
  );
}
