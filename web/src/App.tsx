import { useEffect, useState } from "react";
import { listFirms } from "./api";
import { FirmPanel } from "./components/FirmPanel";
import { PublicData } from "./components/PublicData";
import type { CaseSeed, Firm } from "./types";
import "./App.css";

function App() {
  const [firms, setFirms] = useState<Firm[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [view, setView] = useState<"portfolios" | "public">("portfolios");
  // A portfolio case sent to the Compare form; key changes on every click so the form starts fresh.
  const [seed, setSeed] = useState<{ case: CaseSeed; key: number } | null>(null);

  const compareCase = (c: CaseSeed) => {
    setSeed((s) => ({ case: c, key: (s?.key ?? 0) + 1 }));
    setView("public");
  };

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

      <div className="toggle views">
        <button
          className={`toggle-btn${view === "portfolios" ? " active" : ""}`}
          onClick={() => setView("portfolios")}
        >
          Portfolios
        </button>
        <button
          className={`toggle-btn${view === "public" ? " active" : ""}`}
          onClick={() => {
            setSeed(null); // the toggle opens a blank form
            setView("public");
          }}
        >
          Public data
        </button>
      </div>

      {view === "public" && <PublicData seed={seed} />}

      {view === "portfolios" && (
        <>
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
      {selectedId !== null && <FirmPanel firmId={selectedId} onCompare={compareCase} />}
        </>
      )}
    </main>
  );
}

export default App;