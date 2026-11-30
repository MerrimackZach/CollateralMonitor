import { useEffect, useState } from "react";
import { listFirms } from "./api";
import { FirmPanel } from "./components/FirmPanel";
import type { Firm } from "./types";
import "./App.css";

function App() {
  const [firms, setFirms] = useState<Firm[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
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
      {selectedId !== null && <FirmPanel firmId={selectedId} />}
    </main>
  );
}

export default App;