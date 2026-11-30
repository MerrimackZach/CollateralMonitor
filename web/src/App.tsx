import { useEffect, useState } from "react";
import { getFirm, listFirms } from "./api";
import { formatMoney, formatRatio } from "./format";
import type { Firm, FirmDetail } from "./types";
import "./App.css";

function App() {
  const [firms, setFirms] = useState<Firm[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [detail, setDetail] = useState<FirmDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Runs once, when the page opens: load the list of firms.
  useEffect(() => {
    listFirms()
      .then((list) => {
        setFirms(list);
        setError(null);
        if (list.length > 0) setSelectedId(list[0].id);
      })
      .catch((e: Error) => setError(e.message));
  }, []);

  // Runs whenever the selection changes: load that firm's details.
  useEffect(() => {
    if (selectedId === null) return;
    let cancelled = false; // ignore a slow reply for a firm we've left
    getFirm(selectedId)
      .then((d) => {
        if (cancelled) return;
        setDetail(d);
        setError(null);
      })
      .catch((e: Error) => {
        if (!cancelled) setError(e.message);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedId]);

  const showing = detail !== null && detail.id === selectedId;
  const loading = selectedId !== null && !showing && error === null;

  return (
    <main className="app">
      <header>
        <h1>Litigation Portfolio Collateral Monitor</h1>
        <p className="subtitle">Synthetic data only</p>
      </header>

      <label>
        Portfolio{" "}
        <select
          value={selectedId ?? ""}
          onChange={(e) => setSelectedId(Number(e.target.value))}
        >
          {firms.map((f) => (
            <option key={f.id} value={f.id}>
              {f.name}
            </option>
          ))}
        </select>
      </label>

      {error && <p className="error">Could not load data: {error}</p>}
      {loading && <p>Loading…</p>}

      {showing && (
        <section>
          <h2>
            {detail.name} ({detail.state})
          </h2>
          <dl>
            <dt>Cases</dt>
            <dd>{detail.case_count}</dd>
            {detail.facility && (
              <>
                <dt>Commitment</dt>
                <dd>{formatMoney(detail.facility.commitment_amount)}</dd>
                <dt>Outstanding</dt>
                <dd>{formatMoney(detail.facility.outstanding_balance)}</dd>
                <dt>Minimum coverage</dt>
                <dd>{formatRatio(detail.facility.min_coverage_ratio)}</dd>
              </>
            )}
          </dl>
        </section>
      )}
    </main>
  );
}

export default App;