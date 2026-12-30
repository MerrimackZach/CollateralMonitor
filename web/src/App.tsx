import { useEffect, useState } from "react";
import { getMe, getToken, listAssumptionVersions, listFirms, SIGNED_OUT_EVENT, signOut } from "./api";
import { AssumptionsPage } from "./components/AssumptionsPage";
import { DataRing } from "./components/DataRing";
import { FirmPanel } from "./components/FirmPanel";
import { MdlTracker } from "./components/MdlTracker";
import { NewFirm } from "./components/NewFirm";
import { PublicData } from "./components/PublicData";
import { SignIn } from "./components/SignIn";
import { SignedInContext } from "./session";
import type { AssumptionVersion, CaseSeed, Firm, SignedInUser } from "./types";
import { usePipeline } from "./usePipeline";
import "./App.css";

type View = "portfolios" | "public" | "tracker" | "assumptions";
const VIEWS: { id: View; label: string }[] = [
  { id: "portfolios", label: "Portfolios" },
  { id: "public", label: "Public data" },
  { id: "tracker", label: "MDL tracker" },
  { id: "assumptions", label: "Assumptions" },
];

// Signed in or not (docs/security_plan.md): the sign-in screen, or the dashboard for that user.
function App() {
  const [user, setUser] = useState<SignedInUser | null>(null);
  const [checking, setChecking] = useState(() => getToken() !== null); // a token from before a reload
  const [notice, setNotice] = useState<string | undefined>(undefined);

  // Any request answered 401 (expired or cancelled sign-in) drops the token and lands here.
  useEffect(() => {
    const signedOut = () => {
      setUser(null);
      setNotice("Your sign-in ended. Sign in again to continue.");
    };
    window.addEventListener(SIGNED_OUT_EVENT, signedOut);
    return () => window.removeEventListener(SIGNED_OUT_EVENT, signedOut);
  }, []);

  // After a page reload, check whether the saved token still works.
  useEffect(() => {
    if (getToken() === null) return;
    getMe()
      .then(setUser)
      .catch(() => undefined) // not valid any more: show the sign-in screen
      .finally(() => setChecking(false));
  }, []);

  if (checking) return <main className="app">Checking your sign-in…</main>;
  if (user === null) {
    return (
      <SignIn
        notice={notice}
        onSignedIn={(u) => {
          setUser(u);
          setNotice(undefined);
        }}
      />
    );
  }
  return (
    <SignedInContext.Provider value={user}>
      <Dashboard
        key={user.id}
        user={user}
        onSignOut={() => {
          signOut();
          setUser(null);
          setNotice(undefined);
        }}
      />
    </SignedInContext.Provider>
  );
}

function Dashboard({ user, onSignOut }: { user: SignedInUser; onSignOut: () => void }) {
  const [firms, setFirms] = useState<Firm[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [view, setView] = useState<View>("portfolios");
  // Every assumption version; loaded once, and again after someone approves or rejects one.
  const [versions, setVersions] = useState<AssumptionVersion[]>([]);
  const [versionsLoaded, setVersionsLoaded] = useState(0); // bump to load again
  const pipeline = usePipeline(); // data freshness and Refresh, shared by every tab
  // A portfolio case sent to the Compare form; key changes on every click so the form starts fresh.
  const [seed, setSeed] = useState<{ case: CaseSeed; key: number } | null>(null);
  const [creating, setCreating] = useState(false); // the New firm form is open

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

  useEffect(() => {
    listAssumptionVersions()
      .then(setVersions)
      .catch((e: Error) => setError(e.message));
  }, [versionsLoaded]);
  const inForce = versions.find((v) => v.in_force)?.id ?? null;

  return (
    <main className="app">
      <header className="page-head">
        <div>
          <h1>Litigation Portfolio Collateral Monitor</h1>
          <p className="subtitle">Synthetic data only</p>
        </div>
        <div className="head-right">
          <DataRing view={pipeline} />
          <div className="signed-in">
            <span>
              {user.email} <span className="role-badge">{user.role}</span>
            </span>
            <button type="button" className="cmp-row-btn" onClick={onSignOut}>
              Sign out
            </button>
          </div>
        </div>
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
        {(view === "portfolios" || view === "tracker") && (
          <label className="firm-picker">
            <span>Firm</span>
            <select value={selectedId ?? ""} onChange={(e) => setSelectedId(Number(e.target.value))}>
              {firms.map((f) => (
                <option key={f.id} value={f.id}>
                  {f.demo && user.role !== "admin" ? `${f.name} (demo, read-only)` : f.name}
                </option>
              ))}
            </select>
          </label>
        )}
        {view === "portfolios" && !creating && (
          <button type="button" className="cmp-row-btn" onClick={() => setCreating(true)}>
            + New firm
          </button>
        )}
      </nav>

      {creating && (
        <NewFirm
          onCancel={() => setCreating(false)}
          onCreated={(firm) => {
            setFirms((list) => [...list, firm].sort((a, b) => a.name.localeCompare(b.name)));
            setSelectedId(firm.id);
            setView("portfolios");
            setCreating(false);
          }}
        />
      )}

      {error && <p className="error">Could not load data: {error}</p>}
      {view === "public" && <PublicData seed={seed} />}
      {view === "assumptions" && (
        <AssumptionsPage versions={versions} onDecided={() => setVersionsLoaded((n) => n + 1)} />
      )}
      {view === "tracker" && <MdlTracker firmId={selectedId} pipeline={pipeline} />}
      {view === "portfolios" && selectedId !== null && (
        <FirmPanel firmId={selectedId} onCompare={compareCase} version={inForce} />
      )}
    </main>
  );
}

export default App;