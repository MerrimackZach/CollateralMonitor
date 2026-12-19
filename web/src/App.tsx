import { useEffect, useState } from "react";
import { listFirms } from "./api";
import { DataRing } from "./components/DataRing";
import { FirmPanel } from "./components/FirmPanel";
import { MdlTracker } from "./components/MdlTracker";
import { PublicData } from "./components/PublicData";
import type { CaseSeed, Firm } from "./types";
import { usePipeline } from "./usePipeline";
import "./App.css";

type View = "portfolios" | "public" | "tracker";
const VIEWS: { id: View; label: string }[] = [
  { id: "portfolios", label: "Portfolios" },
  { id: "public", label: "Public data" },
  { id: "tracker", label: "MDL tracker" },
];

function App() {
  const [firms, setFirms] = useState<Firm[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [view, setView] = useState<View>("portfolios");
  const pipeline = usePipeline(); // data freshness and Refresh, shared by every tab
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
      <header className="page-head">
        <div>
          <h1>Litigation Portfolio Collateral Monitor</h1>
          <p className="subtitle">Synthetic data only</p>
        </div>
        <DataRing view={pipeline} />
      </header>

      {/* Tabs on the left; the firm picker on the right, shared by every view that shows a firm. */}
      <nav className="topbar">
        <div className="tabs" role="tablist" aria-label="Views">
          {VIEWS.map((v) => (
            <button
              key={v.id}
              role="tab"
              aria-selected={view === v.id}
              className={`tab${view === v.id ? " active" : ""}`}
              onClick={() => {
                if (v.id === "public") setSeed(null); // the tab opens a blank Compare form
                setView(v.id);
              }}
            >
              {v.label}
            </button>
          ))}
        </div>
        {view !== "public" && (
          <label className="firm-picker">
            <span>Firm</span>
            <select value={selectedId ?? ""} onChange={(e) => setSelectedId(Number(e.target.value))}>
              {firms.map((f) => (
                <option key={f.id} value={f.id}>
                  {f.name}
                </option>
              ))}
            </select>
          </label>
        )}
      </nav>

      {error && <p className="error">Could not load data: {error}</p>}
      {view === "public" && <PublicData seed={seed} />}
      {view === "tracker" && <MdlTracker firmId={selectedId} pipeline={pipeline} />}
      {view === "portfolios" && selectedId !== null && (
        <FirmPanel firmId={selectedId} onCompare={compareCase} />
      )}
    </main>
  );
}

export default App;