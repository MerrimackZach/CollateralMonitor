import { useState } from "react";
import { addKeyDate, deleteKeyDate, getCases, getKeyDates } from "../api";
import { formatMoney, formatPercent, label } from "../format";
import { useFirmData } from "../useFirmData";
import type { KeyDate, KeyDates } from "../types";

// Key dates (docs/key_dates.md): trials, mediations, settlement conferences, hearings and deadlines per case.
// The API works out each date's status and its case's share of the firm's value; this only draws them.

const KINDS: { id: string; label: string }[] = [
  { id: "trial", label: "Trial" },
  { id: "mediation", label: "Mediation" },
  { id: "settlement_conference", label: "Settlement conference" },
  { id: "hearing", label: "Hearing" },
  { id: "deadline", label: "Deadline" },
  { id: "other", label: "Other" },
];

const STATUS_WORDS = { past: "Passed", soon: "Soon", later: "Later" } as const;

function when(d: KeyDate): string {
  if (d.days_away === 0) return "today";
  if (d.days_away > 0) return `in ${d.days_away} day${d.days_away === 1 ? "" : "s"}`;
  return `${-d.days_away} day${d.days_away === -1 ? "" : "s"} ago`;
}

const caseName = (d: { case_id: number; reference: string | null; case_type: string; stage: string }) =>
  `${d.reference ?? `Case ${d.case_id}`} · ${label(d.case_type)}, ${label(d.stage)}`;

function StatusPill({ d }: { d: KeyDate }) {
  return (
    <>
      <span className={`date-status ${d.status}`}>{STATUS_WORDS[d.status]}</span>
      {d.high_impact && (
        <span className="date-status high" title="This case is 5% or more of the firm's present value">
          High impact
        </span>
      )}
    </>
  );
}

// The Summary tab's box: what needs attention now. Draws nothing when nothing is past or soon.
export function UpcomingDates({ firmId, onSeeAll }: { firmId: number; onSeeAll: () => void }) {
  const { data } = useFirmData(getKeyDates, firmId);
  if (data === null || data.past + data.soon === 0) return null;
  const urgent = data.dates.filter((d) => d.status !== "later").slice(0, 4);
  return (
    <section className="card upcoming-dates">
      <h3>Key dates needing attention</h3>
      <p className="muted">
        {data.soon > 0 && `${data.soon} in the next ${data.soon_days} days`}
        {data.soon > 0 && data.past > 0 && "; "}
        {data.past > 0 && `${data.past} passed and may need the case updated`}
        {data.high_impact_soon > 0 &&
          `. ${data.high_impact_soon} high-impact case${data.high_impact_soon === 1 ? "" : "s"} coming up`}
        .
      </p>
      <ul className="upcoming-list">
        {urgent.map((d) => (
          <li key={d.id}>
            <StatusPill d={d} /> <strong>{d.kind_label}</strong> {when(d)} ({d.event_date}): {caseName(d)},{" "}
            {formatPercent(d.share_of_value)} of value
          </li>
        ))}
      </ul>
      <button type="button" className="link-button" onClick={onSeeAll}>
        See all key dates
      </button>
    </section>
  );
}

function AddDate({ firmId, onAdded }: { firmId: number; onAdded: () => void }) {
  const cases = useFirmData(getCases, firmId);
  const [caseId, setCaseId] = useState("");
  const [kind, setKind] = useState("trial");
  const [date, setDate] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // Largest cases first: those are the dates that matter most.
  const sorted = [...(cases.data ?? [])].sort((a, b) => Number(b.projected_fee) - Number(a.projected_fee));

  const submit = () => {
    if (caseId === "") return setError("Choose a case.");
    if (date === "") return setError("Choose a date.");
    setBusy(true);
    setError(null);
    addKeyDate(firmId, Number(caseId), { kind, event_date: date, note })
      .then(() => {
        setDate("");
        setNote("");
        onAdded();
      })
      .catch((e: Error) => setError(e.message)) // the API's own words
      .finally(() => setBusy(false));
  };

  return (
    <div className="decision key-date-form">
      <h4>Add a key date</h4>
      <div className="key-date-fields">
        <label>
          <span>Case</span>
          <select value={caseId} onChange={(e) => setCaseId(e.target.value)} disabled={cases.data === null}>
            <option value="">{cases.data === null ? "Loading cases…" : "Choose a case (largest first)"}</option>
            {sorted.map((c) => (
              <option key={c.id} value={c.id}>
                {c.reference ?? `Case ${c.id}`} · {label(c.case_type)}, {label(c.stage)} · {formatMoney(c.projected_fee)}
              </option>
            ))}
          </select>
        </label>
        <label>
          <span>Kind</span>
          <select value={kind} onChange={(e) => setKind(e.target.value)}>
            {KINDS.map((k) => (
              <option key={k.id} value={k.id}>
                {k.label}
              </option>
            ))}
          </select>
        </label>
        <label>
          <span>Date</span>
          <input type="date" value={date} onChange={(e) => setDate(e.target.value)} />
        </label>
        <label className="key-date-note">
          <span>Note (optional, no names or docket numbers)</span>
          <input type="text" value={note} maxLength={200} onChange={(e) => setNote(e.target.value)} />
        </label>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="decision-buttons">
        <button type="button" className="decision-approve" disabled={busy} onClick={submit}>
          Add date
        </button>
      </div>
    </div>
  );
}

function DatesTable({ data, canChange, onDelete }: { data: KeyDates; canChange: boolean; onDelete: (d: KeyDate) => void }) {
  return (
    <div className="table-scroll">
      <table className="table key-dates-table">
        <thead>
          <tr>
            <th>Date</th>
            <th>Status</th>
            <th>What</th>
            <th>Case</th>
            <th className="num">Share of value</th>
            <th>Note</th>
            {canChange && <th aria-label="Actions" />}
          </tr>
        </thead>
        <tbody>
          {data.dates.map((d) => (
            <tr key={d.id} className={d.status === "past" ? "key-date-past" : undefined}>
              <td>
                {d.event_date}
                <div className="muted">{when(d)}</div>
              </td>
              <td>
                <StatusPill d={d} />
              </td>
              <td>{d.kind_label}</td>
              <td>{caseName(d)}</td>
              <td className="num">{formatPercent(d.share_of_value)}</td>
              <td>{d.note ?? ""}</td>
              {canChange && (
                <td>
                  <button type="button" className="link-button" onClick={() => onDelete(d)}>
                    Delete
                  </button>
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// The Key dates tab: every date, soonest first, and (for firms the user may change) a form to add one.
export function KeyDatesTab({ firmId, canChange }: { firmId: number; canChange: boolean }) {
  const [reload, setReload] = useState(0);
  const { data, error, loading } = useFirmData(getKeyDates, firmId, reload);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  const remove = (d: KeyDate) => {
    if (!window.confirm(`Delete the ${d.kind_label.toLowerCase()} on ${d.event_date}?`)) return;
    setDeleteError(null);
    deleteKeyDate(firmId, d.id)
      .then(() => setReload((n) => n + 1))
      .catch((e: Error) => setDeleteError(e.message));
  };

  return (
    <section>
      <h3>Key dates</h3>
      <p className="muted">
        Trials, mediations, settlement conferences, hearings and deadlines. A trial is a single day that can win or
        lose a case outright, so dates on cases worth {data ? formatPercent(data.high_impact_share) : "5%"} or more of
        the firm's value are marked high impact. Passed dates usually mean the case needs updating.
      </p>
      {error ? (
        <p className="error">Could not load key dates: {error}</p>
      ) : loading || data === null ? (
        <p>Loading…</p>
      ) : (
        <>
          <p>
            <strong>{data.soon}</strong> in the next {data.soon_days} days · <strong>{data.later}</strong> later ·{" "}
            <strong>{data.past}</strong> passed
            {data.high_impact_soon > 0 && (
              <>
                {" "}
                · <strong>{data.high_impact_soon}</strong> high-impact case{data.high_impact_soon === 1 ? "" : "s"}{" "}
                coming up
              </>
            )}
          </p>
          {data.dates.length === 0 ? (
            <p className="muted">No key dates yet{canChange ? ": add one below." : "."}</p>
          ) : (
            <DatesTable data={data} canChange={canChange} onDelete={remove} />
          )}
          {deleteError && <p className="error" role="alert">{deleteError}</p>}
        </>
      )}
      {canChange && <AddDate firmId={firmId} onAdded={() => setReload((n) => n + 1)} />}
      {!canChange && <p className="muted">The demo firms are read-only: create your own firm to add dates.</p>}
    </section>
  );
}
