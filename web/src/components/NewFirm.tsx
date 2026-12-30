import { useState } from "react";
import { createFirm } from "../api";
import type { FirmDetail } from "../types";

// A form for a new firm and its loan (POST /firms). The person who creates it owns it: an analyst sees and edits
// only the firms they create, plus the read-only demo firms (docs/security_plan.md).
export function NewFirm({ onCreated, onCancel }: { onCreated: (firm: FirmDetail) => void; onCancel: () => void }) {
  const [name, setName] = useState("");
  const [state, setState] = useState("NY");
  const [commitment, setCommitment] = useState("1000000");
  const [balance, setBalance] = useState("0");
  const [maturity, setMaturity] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  return (
    <form
      className="card new-firm"
      onSubmit={(e) => {
        e.preventDefault();
        setBusy(true);
        setError(null);
        createFirm({
          name: name.trim(),
          state: state.trim().toUpperCase(),
          commitment_amount: commitment || "0",
          outstanding_balance: balance || "0",
          maturity_date: maturity || null,
        })
          .then(onCreated)
          .catch((err: Error) => setError(err.message))
          .finally(() => setBusy(false));
      }}
    >
      <h3>New firm</h3>
      <p className="muted">
        Use a made-up name: the app needs no real firm or client names. Add its cases afterwards on the firm's
        Import tab.
      </p>
      <div className="cmp-form">
        <label>
          Firm name
          <input type="text" required maxLength={200} value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <label>
          State
          <input type="text" required maxLength={2} value={state} onChange={(e) => setState(e.target.value.toUpperCase())} />
        </label>
        <label>
          Loan commitment ($)
          <input type="number" min="1" step="any" required value={commitment} onChange={(e) => setCommitment(e.target.value)} />
        </label>
        <label>
          Amount lent so far ($)
          <input type="number" min="0" step="any" value={balance} onChange={(e) => setBalance(e.target.value)} />
        </label>
        <label>
          Loan matures (optional)
          <input type="date" value={maturity} onChange={(e) => setMaturity(e.target.value)} />
        </label>
      </div>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <div className="decision-buttons">
        <button type="submit" className="cmp-submit" disabled={busy}>
          {busy ? "Creating…" : "Create firm"}
        </button>
        <button type="button" className="cmp-row-btn" onClick={onCancel} disabled={busy}>
          Cancel
        </button>
      </div>
    </form>
  );
}
