import { useEffect, useState } from "react";
import { decideVersion, getProposalReview, modelStudyReportPath, withdrawVersion } from "../api";
import { useIsAdmin, useSignedIn } from "../session";
import { DownloadButton } from "./DownloadButton";
import { ProposeChange } from "./ProposeChange";
import { formatMoney, formatPercent, label } from "../format";
import type { AssumptionVersion, CellChange, FirmReview, ProposalReview } from "../types";

// The Assumptions tab (recalibration step 6b): every version, the one waiting for a decision, and a form to
// propose a change by typing new values (docs/editable_assumptions.md),
// with everything the plan says a person must see before approving it. The rules (a written reason
// when a borrowing base rises, no approving an out-of-date proposal) are enforced by the API;
// this page shows them and passes on its answer.

const pct = (v: number | null) => (v === null ? "–" : formatPercent(v));
const signed = (v: string) => {
  const n = Number(v); // display only
  return `${n >= 0 ? "+" : "−"}${formatMoney(String(Math.abs(n)))}`;
};
const when = (iso: string | null) => (iso === null ? "" : new Date(iso).toLocaleDateString());

function CellRow({ c }: { c: CellChange }) {
  return (
    <tr>
      <td>
        {label(c.case_type)}, {label(c.stage)}
        {c.tail_warning && <span className="lr-whatif">tail</span>}
      </td>
      <td className="num">
        {formatPercent(Number(c.recovery_before))} → <strong>{formatPercent(Number(c.recovery_after))}</strong>
      </td>
      <td className="num">{pct(c.public_recovery)}</td>
      <td className="num">
        {c.median_years_before.toFixed(2)} → <strong>{c.median_years_after.toFixed(2)}</strong>
      </td>
      <td className="num">
        {formatPercent(c.ended_12_before)} → <strong>{formatPercent(c.ended_12_after)}</strong>
      </td>
      <td className="num">{pct(c.public_ended_12)}</td>
      <td className="num">
        {c.z_timing === null ? "–" : c.z_timing.toFixed(2)} / {c.z_recovery === null ? "–" : c.z_recovery.toFixed(2)}
      </td>
    </tr>
  );
}

function FirmCard({ f }: { f: FirmReview }) {
  const change = (Number(f.after.borrowing_base) - Number(f.before.borrowing_base)).toFixed(2);
  return (
    <div className="card review-firm">
      <div className="review-firm-head">
        <strong>{f.name}</strong>
        <span className="muted">loan {formatMoney(f.outstanding)}</span>
        {f.borrowing_base_rises && <span className="lr-whatif">base rises</span>}
        {f.watch && <span className="lr-whatif">loan above safe</span>}
      </div>
      <table className="table">
        <tbody>
          <tr>
            <td>Borrowing base</td>
            <td className="num">{formatMoney(f.before.borrowing_base)}</td>
            <td className="num">→ {formatMoney(f.after.borrowing_base)}</td>
            <td className="num">{signed(change)}</td>
          </tr>
          <tr>
            <td>Present value</td>
            <td className="num">{formatMoney(f.before.present_value)}</td>
            <td className="num">→ {formatMoney(f.after.present_value)}</td>
            <td />
          </tr>
          <tr>
            <td>Covenant status</td>
            <td className="num">{f.before.covenant_level}</td>
            <td className="num">→ {f.after.covenant_level}</td>
            <td />
          </tr>
          <tr>
            <td>Breach chance</td>
            <td className="num">{pct(f.before.breach_probability)}</td>
            <td className="num">→ {pct(f.after.breach_probability)}</td>
            <td />
          </tr>
        </tbody>
      </table>
      <div className="muted">
        Borrowing base change from {f.steps.map((s) => `${s.step} ${signed(s.borrowing_base)}`).join(", ")}.
      </div>
      <div className="muted">
        Safe borrowing base under this version {formatMoney(f.safe_borrowing_base)}; with every assumed tail at half
        speed {formatMoney(f.half_tail_borrowing_base)}.
      </div>
    </div>
  );
}

function Decision({ review, onDecided }: { review: ProposalReview; onDecided: () => void }) {
  const isAdmin = useIsAdmin();
  const [name, setName] = useState("");
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const decide = (decision: "approve" | "reject") => {
    if (name.trim() === "") return setError("Type your name first.");
    if (decision === "approve" && review.reason_required && reason.trim() === "") {
      return setError("A borrowing base rises under this version, so approving it needs a written reason.");
    }
    const question =
      decision === "approve"
        ? `Approve version ${review.version_id}? Every firm's figures will use it from now on.`
        : `Reject version ${review.version_id}? It stays in the history and changes nothing.`;
    if (!window.confirm(question)) return;
    setBusy(true);
    setError(null);
    decideVersion(review.version_id, decision, name, reason)
      .then(onDecided)
      .catch((e: Error) => setError(e.message)) // the API's own words: out of date, missing reason, ...
      .finally(() => setBusy(false));
  };

  if (!isAdmin) {
    return (
      <div className="decision">
        <h4>Decide</h4>
        <p className="muted">Only an admin can approve or reject a version.</p>
      </div>
    );
  }

  return (
    <div className="decision">
      <h4>Decide</h4>
      <label className="decision-field">
        <span>Your name</span>
        <input value={name} onChange={(e) => { setName(e.target.value); setError(null); }} maxLength={100} />
      </label>
      <label className="decision-field">
        <span>Reason{review.reason_required ? " (required: a borrowing base rises)" : " (optional)"}</span>
        <textarea value={reason} onChange={(e) => { setReason(e.target.value); setError(null); }} rows={3} />
      </label>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="decision-buttons">
        <button type="button" className="decision-approve" disabled={busy || review.out_of_date} onClick={() => decide("approve")}>
          Approve version {review.version_id}
        </button>
        <button type="button" disabled={busy} onClick={() => decide("reject")}>
          Reject
        </button>
      </div>
      <p className="muted">{review.names_note}</p>
    </div>
  );
}

// Who proposed the waiting version, and a Withdraw button for them or an admin (the API checks this too).
function Proposer({ version, onWithdrawn }: { version: AssumptionVersion; onWithdrawn: () => void }) {
  const user = useSignedIn();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const mayWithdraw = user !== null && (user.role === "admin" || user.email === version.proposed_by);

  const withdraw = () => {
    if (!window.confirm(`Withdraw version ${version.id}? It is deleted, and nothing changes.`)) return;
    setBusy(true);
    withdrawVersion(version.id)
      .then(onWithdrawn)
      .catch((e: Error) => setError(e.message))
      .finally(() => setBusy(false));
  };

  return (
    <div className="proposer">
      <span className="muted">
        {version.proposed_by ? `Proposed by ${version.proposed_by}` : "Proposed from court data"} on{" "}
        {when(version.created_at)}.
      </span>
      {mayWithdraw && (
        <button type="button" className="proposer-withdraw" disabled={busy} onClick={withdraw}>
          Withdraw
        </button>
      )}
      {error && <span className="error" role="alert"> {error}</span>}
    </div>
  );
}

export function AssumptionsPage({ versions, onDecided }: { versions: AssumptionVersion[]; onDecided: () => void }) {
  const waiting = versions.find((v) => v.status === "proposed") ?? null;
  const inForce = versions.find((v) => v.in_force) ?? null;
  const [review, setReview] = useState<{ id: number; data: ProposalReview } | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Load the waiting proposal's review (it runs the simulations, so it takes a few seconds).
  useEffect(() => {
    if (waiting === null) return;
    let cancelled = false;
    getProposalReview(waiting.id)
      .then((data) => !cancelled && setReview({ id: waiting.id, data }))
      .catch((e: Error) => !cancelled && setError(e.message));
    return () => {
      cancelled = true;
    };
  }, [waiting]);

  const current = review !== null && waiting !== null && review.id === waiting.id ? review.data : null;
  const changed = current?.cells.filter((c) => c.timing_changed || c.recovery_changed) ?? [];

  return (
    <>
      <h2>Assumptions</h2>
      <p className="subtitle">
        The recovery chances and timing behind every figure. Each version is dated and kept; a new one applies
        only once a person approves it.
      </p>
      <p className="muted">
        What if these values are wrong, and what drives a portfolio's risk? The model study answers both, with
        assumption ranges on the demo firms and a study of 300 synthetic firms (docs/firm_study.md).{" "}
        <DownloadButton path={modelStudyReportPath} filename="model-study.pdf" label="Export model study PDF" />
      </p>

      {waiting !== null && <Proposer version={waiting} onWithdrawn={onDecided} />}
      {waiting === null ? (
        <>
          <p className="muted">No proposal is waiting for a decision.</p>
          {inForce !== null && <ProposeChange inForce={inForce} onProposed={onDecided} />}
        </>
      ) : error ? (
        <p className="error">Could not load the review of version {waiting.id}: {error}</p>
      ) : current === null ? (
        <p>Working out version {waiting.id}'s effect on every firm…</p>
      ) : (
        <section>
          <h3>
            Version {current.version_id} is waiting: {waiting.description}
          </h3>
          {current.out_of_date && (
            <div className="alert-banner breach" role="status">
              It was compared with version {current.based_on}, but version {current.in_force} is now in force, so it
              can't be approved. Make the proposal again.
            </div>
          )}
          {current.warnings.length > 0 && (
            <ul className="review-warnings">
              {current.warnings.map((w) => (
                <li key={w.message}>{w.message}</li>
              ))}
            </ul>
          )}

          <h4>What changes</h4>
          <div className="table-scroll">
            <table className="table">
              <thead>
                <tr>
                  <th>Case type, stage</th>
                  <th className="num">Recovery</th>
                  <th className="num">Court data</th>
                  <th className="num">Median years left</th>
                  <th className="num">Ends within 12 months</th>
                  <th className="num">Court data</th>
                  <th className="num">Weight on data (timing / recovery)</th>
                </tr>
              </thead>
              <tbody>
                {changed.map((c) => (
                  <CellRow key={`${c.case_type}-${c.stage}`} c={c} />
                ))}
              </tbody>
            </table>
          </div>
          <p className="muted">
            {current.cells.length - changed.length} of {current.cells.length} assumptions are unchanged. "Weight on
            data" is Z = n / (n + k): 1 means the court data alone, 0 means the version it replaces.
          </p>

          <h4>What it does to each firm</h4>
          <div className="review-firms">
            {current.firms.map((f) => (
              <FirmCard key={f.firm_id} f={f} />
            ))}
          </div>

          <Decision review={current} onDecided={onDecided} />
        </section>
      )}

      <section>
        <h3>History</h3>
        <table className="table history-table">
          <colgroup>
            <col className="history-version" />
            <col className="history-status" />
            <col className="history-description" />
            <col className="history-decided" />
            <col />
          </colgroup>
          <thead>
            <tr>
              <th>Version</th>
              <th>Status</th>
              <th>Description</th>
              <th>Decided</th>
              <th>Reason</th>
            </tr>
          </thead>
          <tbody>
            {[...versions].reverse().map((v) => (
              <tr key={v.id}>
                <td className="version-cell">
                  {v.id}
                  {v.in_force && <span className="lr-whatif">in force</span>}
                </td>
                <td>{v.status}</td>
                <td>
                  {v.description}
                  {v.proposed_by && <div className="muted">Proposed by {v.proposed_by}</div>}
                </td>
                <td>{v.decided_by ? `${v.decided_by}, ${when(v.decided_at)}` : "–"}</td>
                <td>{v.reason ?? "–"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </>
  );
}
