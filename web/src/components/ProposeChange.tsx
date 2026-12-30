import { useEffect, useState } from "react";
import { getVersionCells, proposeEdit } from "../api";
import { label } from "../format";
import type { AssumptionCell, AssumptionVersion, CellEdit } from "../types";

// Propose a change to the assumptions by typing new values (docs/editable_assumptions.md). Anyone signed in may
// propose; only an admin may approve, on the review that appears once the proposal is made. Nothing changes
// until then. The API checks every value; this form only catches typos early.

const key = (c: { case_type: string; stage: string }) => `${c.case_type}/${c.stage}`;

// Recovery chances are typed as percentages (65) and sent as decimals ("0.65").
const toPercent = (decimal: string) => String(Number((Number(decimal) * 100).toFixed(2)));
function toDecimal(percent: string): string | null {
  const n = Number(percent);
  if (percent.trim() === "" || !Number.isFinite(n)) return null;
  return (n / 100).toFixed(4).replace(/0+$/, "").replace(/\.$/, "");
}

interface Typed {
  percent: string;
  years: string;
}

export function ProposeChange({ inForce, onProposed }: { inForce: AssumptionVersion; onProposed: () => void }) {
  const [open, setOpen] = useState(false);
  const [cells, setCells] = useState<AssumptionCell[] | null>(null);
  const [typed, setTyped] = useState<Record<string, Typed>>({});
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // Start from the version in force, each time the form opens.
  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    getVersionCells(inForce.id)
      .then((loaded) => {
        if (cancelled) return;
        setCells(loaded);
        setTyped(Object.fromEntries(loaded.map((c) => [key(c), { percent: toPercent(c.probability), years: c.years }])));
      })
      .catch((e: Error) => !cancelled && setError(e.message));
    return () => {
      cancelled = true;
    };
  }, [open, inForce.id]);

  if (!open) {
    return (
      <div className="propose">
        <button type="button" className="propose-open" onClick={() => setOpen(true)}>
          Propose a change
        </button>
        <span className="muted"> Type new recovery chances or timing; an admin reviews and approves it.</span>
      </div>
    );
  }

  // What differs from the version in force, and anything that can't be right.
  const changes: CellEdit[] = [];
  const problems: string[] = [];
  for (const c of cells ?? []) {
    const t = typed[key(c)];
    if (!t) continue;
    const name = `${label(c.case_type)}, ${label(c.stage)}`;
    const edit: CellEdit = { case_type: c.case_type, stage: c.stage };
    const probability = toDecimal(t.percent);
    if (probability === null || Number(probability) < 0.01 || Number(probability) > 0.99) {
      problems.push(`${name}: recovery chance must be between 1% and 99%.`);
    } else if (Number(probability) !== Number(c.probability)) {
      edit.probability = probability;
    }
    const years = Number(t.years);
    if (t.years.trim() === "" || !Number.isFinite(years) || years < 0.1 || years > 15) {
      problems.push(`${name}: years must be between 0.1 and 15.`);
    } else if (years !== Number(c.years)) {
      edit.years = t.years.trim();
    }
    if (edit.probability !== undefined || edit.years !== undefined) changes.push(edit);
  }
  const changedKeys = new Set(changes.map(key));

  const update = (k: string, field: keyof Typed, value: string) => {
    setTyped((old) => ({ ...old, [k]: { ...old[k], [field]: value } }));
    setError(null);
  };

  const submit = () => {
    if (problems.length > 0) return setError(problems[0]);
    if (changes.length === 0) return setError("Nothing has changed yet.");
    if (reason.trim() === "") return setError("Say why you are proposing this change.");
    setBusy(true);
    setError(null);
    proposeEdit(reason, changes)
      .then(() => {
        setOpen(false);
        setReason("");
        onProposed(); // the page reloads the versions and shows the new proposal's review
      })
      .catch((e: Error) => setError(e.message)) // the API's own words
      .finally(() => setBusy(false));
  };

  return (
    <div className="decision propose-form">
      <h4>Propose a change to version {inForce.id}</h4>
      {cells === null ? (
        error ? <p className="error">{error}</p> : <p className="muted">Loading the assumptions in force…</p>
      ) : (
        <>
          <div className="table-scroll">
            <table className="table propose-grid">
              <thead>
                <tr>
                  <th>Case type, stage</th>
                  <th className="num">Recovery chance (%)</th>
                  <th className="num">Expected years left</th>
                </tr>
              </thead>
              <tbody>
                {cells.map((c) => {
                  const k = key(c);
                  return (
                    <tr key={k} className={changedKeys.has(k) ? "propose-changed" : undefined}>
                      <td>
                        {label(c.case_type)}, {label(c.stage)}
                      </td>
                      <td className="num">
                        <input
                          type="number"
                          step="any"
                          inputMode="decimal"
                          aria-label={`Recovery chance for ${label(c.case_type)}, ${label(c.stage)}`}
                          value={typed[k]?.percent ?? ""}
                          onChange={(e) => update(k, "percent", e.target.value)}
                        />
                        <span className="muted propose-was">was {toPercent(c.probability)}</span>
                      </td>
                      <td className="num">
                        <input
                          type="number"
                          step="any"
                          inputMode="decimal"
                          aria-label={`Expected years for ${label(c.case_type)}, ${label(c.stage)}`}
                          value={typed[k]?.years ?? ""}
                          disabled={c.measured_timing}
                          title={c.measured_timing ? "Measured from court data, so it can't be typed in" : undefined}
                          onChange={(e) => update(k, "years", e.target.value)}
                        />
                        <span className="muted propose-was">
                          {c.measured_timing ? "court data" : `was ${c.years}`}
                        </span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <p className="muted">
            {changes.length === 0
              ? "Change any value above; changed rows are highlighted."
              : `${changes.length} of ${cells.length} cells changed.`}{" "}
            Timing measured from court data stays as measured; its recovery chance can still change.
          </p>
          <label className="decision-field">
            <span>Why are you proposing this? (required)</span>
            <textarea value={reason} onChange={(e) => { setReason(e.target.value); setError(null); }} rows={3} maxLength={500} />
          </label>
          {error && <p className="error" role="alert">{error}</p>}
          <div className="decision-buttons">
            <button type="button" className="decision-approve" disabled={busy} onClick={submit}>
              Propose {changes.length > 0 ? `${changes.length} change${changes.length === 1 ? "" : "s"}` : "change"}
            </button>
            <button type="button" disabled={busy} onClick={() => { setOpen(false); setError(null); }}>
              Cancel
            </button>
          </div>
        </>
      )}
    </div>
  );
}
